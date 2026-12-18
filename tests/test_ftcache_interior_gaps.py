"""Candles missing in the middle of a cached series are refetched, not served as complete."""

import asyncio
import json
import time

import pytest

from freqtrade.ohlcv_cache.daemon import Daemon
from freqtrade.ohlcv_cache.persistence import FeatherPersistence
from freqtrade.ohlcv_cache.store import CandleSeries, CandleStore


TF = 3_600_000
PAIR = "SUI/USDC:USDC"
KEY = ("hyperliquid", "futures", PAIR, "1h", "futures", TF)


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    """Mid-candle wall clock, so that no test straddles a candle boundary."""
    now_s = (int(time.time() * 1000) // TF * TF + TF // 2) / 1000
    monkeypatch.setattr(time, "time", lambda: now_s)


class _Fetcher:
    """Exchange whose candles at `no_trade` timestamps do not exist."""

    def __init__(self):
        self.calls = []
        self.fail = False
        self.no_trade = set()

    async def fetch_ohlcv(self, pair, timeframe, since_ms, limit, candle_type, **kw):
        self.calls.append((since_ms, limit))
        if self.fail:
            raise RuntimeError("exchange down")
        ts = [since_ms + i * TF for i in range(limit)]
        return [[t, 1, 2, 0.5, 1.5, 200.0] for t in ts if t <= _ago(0) and t not in self.no_trade]


def _ago(n: int) -> int:
    """Open timestamp of the candle `n` periods before the forming one."""
    return int(time.time() * 1000) // TF * TF - n * TF


def _rows(first_ago: int, last_ago: int):
    return [[_ago(i), 1, 1, 1, 1, 100.0] for i in range(first_ago, last_ago - 1, -1)]


def _daemon(tmp_path, dry=True, cfg=None):
    d = Daemon(str(tmp_path / "t.sock"), cfg or {})
    fetcher = _Fetcher()
    d._get_fetcher = lambda ex, mode: fetcher
    d._schedule_swr_refresh = lambda *a, **k: None
    d.registry.register("bot", {"exchange": "hyperliquid", "dry_run": dry}, 1)
    return d, d.store.get_or_create(*KEY), fetcher


def _fetch(d, *, since_ms=None, limit=100):
    req = {
        "op": "fetch",
        "req_id": "r",
        "exchange": "hyperliquid",
        "trading_mode": "futures",
        "pair": PAIR,
        "timeframe": "1h",
        "candle_type": "futures",
        "since_ms": since_ms,
        "limit": limit,
    }
    return asyncio.run(d._handle_fetch(req, conn_id=1))


def _missing(resp) -> list[int]:
    ts = [int(row[0]) for row in resp["data"]]
    return sorted(set(range(ts[0], ts[-1] + TF, TF)) - set(ts))


def _restart(tmp_path, series_rows, strip_meta=()):
    """Persist `series_rows` (list of blocks) and load them in a new daemon."""
    root = tmp_path / "cache"
    before = CandleStore()
    s = before.get_or_create(*KEY)
    for rows in series_rows:
        s.merge(rows)
    assert FeatherPersistence(root, before).flush_dirty() == 1
    if strip_meta:
        for p in root.rglob("*.meta.json"):
            meta = json.loads(p.read_text())
            p.write_text(json.dumps({k: v for k, v in meta.items() if k not in strip_meta}))
    d, _, fetcher = _daemon(tmp_path, cfg={"persistence_path": str(root)})
    assert d.persistence.load_all() == 1
    return d, d.store.get_or_create(*KEY), fetcher


@pytest.mark.parametrize("dry", [True, False])
def test_funding_fee_request_does_not_leave_a_hole(tmp_path, dry):
    """The bot lives on websocket candles, so the cached tail is 70 h old when a
    trade opens; the funding fee calculation asks for 1h candles since the open."""
    d, series, _ = _daemon(tmp_path, dry)
    series.merge(_rows(150, 70))
    _fetch(d, since_ms=_ago(2), limit=5000)

    resp = _fetch(d)  # later: the bot reloads its whole history from the cache

    assert resp["ok"]
    assert len(resp["data"]) == 100
    assert _missing(resp) == []


def test_only_the_hole_is_refetched_and_only_once(tmp_path):
    d, _, fetcher = _daemon(tmp_path)
    _fetch(d, since_ms=_ago(150), limit=80)
    _fetch(d, since_ms=_ago(2), limit=5000)
    fetcher.calls.clear()

    _fetch(d)
    assert (_ago(70), 68) in fetcher.calls
    assert sum(limit for _, limit in fetcher.calls) < 80
    fetcher.calls.clear()
    _fetch(d)
    assert fetcher.calls == []


def test_request_outside_the_hole_does_not_pay_for_it(tmp_path):
    d, series, fetcher = _daemon(tmp_path)
    series.merge(_rows(150, 70))
    _fetch(d, since_ms=_ago(2), limit=5000)
    fetcher.calls.clear()

    _fetch(d, since_ms=_ago(140), limit=20)

    assert fetcher.calls == []
    assert series.holes


def test_failed_refill_is_retried(tmp_path):
    d, series, fetcher = _daemon(tmp_path)
    series.merge(_rows(150, 70))
    _fetch(d, since_ms=_ago(2), limit=5000)
    fetcher.fail = True
    _fetch(d)
    assert series.holes

    fetcher.fail = False
    assert _missing(_fetch(d)) == []
    assert not series.holes


def test_candles_the_exchange_does_not_have_are_asked_once(tmp_path):
    """Illiquid pair: no trade, no candle. Neither a refetch loop nor a wrong
    'earliest available' bound that would cut the older history."""
    d, series, fetcher = _daemon(tmp_path)
    series.merge(_rows(150, 70))
    fetcher.no_trade = {_ago(i) for i in range(69, 40, -1)}
    _fetch(d, since_ms=_ago(2), limit=5000)

    resp = _fetch(d)
    assert _missing(resp) == sorted(fetcher.no_trade)
    assert series.earliest_available_ts is None
    assert not series.holes
    fetcher.calls.clear()
    assert len(_fetch(d)["data"]) == len(resp["data"])
    assert fetcher.calls == []


@pytest.mark.parametrize("strip_meta", [(), ("holes",)], ids=["new meta", "meta before the fix"])
def test_holes_already_on_disk_are_healed(tmp_path, strip_meta):
    d, series, _ = _restart(tmp_path, [_rows(150, 70), _rows(30, 0)], strip_meta)
    assert series.holes == [(_ago(69), _ago(30))]
    assert _missing(_fetch(d)) == []
    assert not series.holes


def test_verified_absent_candles_are_not_asked_again_after_a_restart(tmp_path):
    d, _, fetcher = _restart(tmp_path, [_rows(150, 70), _rows(30, 0)], ("holes",))
    fetcher.no_trade = {_ago(i) for i in range(69, 30, -1)}
    _fetch(d)
    assert d.persistence.flush_dirty() == 1

    d2, _, fetcher2 = _daemon(tmp_path, cfg={"persistence_path": str(tmp_path / "cache")})
    assert d2.persistence.load_all() == 1
    _fetch(d2)
    assert fetcher2.calls == []


def _series(rows=()):
    s = CandleSeries(*KEY)
    if rows:
        s.merge(rows)
    return s


def test_merge_tracks_holes_on_both_sides():
    s = _series(_rows(60, 50))
    s.merge(_rows(80, 70))
    s.merge(_rows(40, 30))
    assert s.holes == [(_ago(69), _ago(60)), (_ago(49), _ago(40))]
    s.merge(_rows(65, 64), fetched_at_ms=_ago(0), covered=(_ago(65), _ago(63)))
    assert s.holes == [(_ago(69), _ago(65)), (_ago(63), _ago(60)), (_ago(49), _ago(40))]
    s.trim_to(22)
    assert s.holes == [(_ago(49), _ago(40))]


def test_contiguous_and_overlapping_merges_leave_no_hole():
    s = _series(_rows(60, 50))
    s.merge(_rows(49, 40))
    s.merge(_rows(45, 30))
    s.merge(_rows(70, 61))
    assert s.holes == []
