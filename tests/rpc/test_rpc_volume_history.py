import logging
from datetime import UTC, datetime, timedelta

import pandas as pd

from freqtrade.configuration.timerange import TimeRange
from freqtrade.enums import CandleType
from freqtrade.rpc import RPC
from tests.conftest import get_patched_freqtradebot, log_has_re


def _daily(days: int) -> pd.DataFrame:
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    dates = pd.date_range(end=end, periods=days, freq="1D", tz="UTC")
    return pd.DataFrame(
        {"date": dates, "open": 1.0, "high": 1.0, "low": 1.0, "close": 2.0, "volume": 10.0}
    )


def test_volume_history_uses_memory_without_warning(default_conf, mocker, caplog, tmp_path):
    caplog.set_level(logging.WARNING)
    default_conf["user_data_dir"] = tmp_path
    freqtradebot = get_patched_freqtradebot(mocker, default_conf)
    rpc = RPC(freqtradebot)
    RPC._volume_cache.clear()
    mocker.patch.object(
        type(freqtradebot.pairlists),
        "whitelist",
        new_callable=mocker.PropertyMock,
        return_value=["ETH/BTC", "XRP/BTC"],
    )
    in_memory = _daily(40)
    mocker.patch.object(
        freqtradebot.dataprovider,
        "ohlcv",
        side_effect=lambda pair, *a, **k: in_memory.copy() if pair == "ETH/BTC" else pd.DataFrame(),
    )

    res = rpc._rpc_volume_history(30, "1d")
    RPC._volume_cache.clear()

    # XRP/BTC has neither in-memory candles nor a file: no warning any more.
    assert not log_has_re(r"No history for .*", caplog)
    assert res["data_coverage_pct"] == 50.0
    since = (datetime.now(UTC) - timedelta(days=30)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    window = in_memory[in_memory["date"] >= since]
    total = sum(b["exchange_volume"] for b in res["buckets"])
    assert round(total, 2) == round(float((window["volume"] * window["close"]).sum()), 2)


def test_volume_history_candles_falls_back_to_disk_quietly(default_conf, mocker, tmp_path):
    freqtradebot = get_patched_freqtradebot(mocker, default_conf)
    rpc = RPC(freqtradebot)
    mocker.patch.object(freqtradebot.dataprovider, "ohlcv", return_value=pd.DataFrame())
    load = mocker.patch(
        "freqtrade.data.history.datahandlers.idatahandler.IDataHandler.ohlcv_load",
        return_value=_daily(5),
    )

    out = rpc._volume_history_candles(
        ["ETH/BTC"], tmp_path, TimeRange.parse_timerange("20200101-"), CandleType.SPOT
    )

    assert len(out["ETH/BTC"]) == 5
    assert load.call_args.kwargs["warn_no_data"] is False
