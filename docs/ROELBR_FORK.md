# roelbr fork — change log

Changes made in this fork of [titouannwtt/freqtrade-ultimate](https://github.com/titouannwtt/freqtrade-ultimate),
why they were made, and where they are. The fork exists to run
[NostalgiaForInfinityX8](https://github.com/iterativv/NostalgiaForInfinity) on Hyperliquid
futures; the strategy side is documented separately in
[roelbr/nfi8-alternative](https://github.com/roelbr/nfi8-alternative).

All code changes come with tests; commit messages are in French, following the upstream fork.

## Code changes

| Date | Commit | Area | Problem | Fix | Tests | Status |
|---|---|---|---|---|---|---|
| 2026-11-30 | `74deda392` | ftcache | After a daemon restart, a series reloaded from disk could be served stale (stale-while-revalidate). A dry-run bot never triggers a background refresh, so without a live bot the series stayed up to 3 candles behind. | A disk-loaded series is marked `needs_sync_refresh`: no SWR until the first successful live request. | `test_ftcache_disk_load_refresh.py` | PR #50, fork main, image |
| 2026-11-30 | `e7be6ec73` | websocket | A pair was unsubscribed after `timeframe + 20 s` without a request. A dry-run bot can wake up to 126 s after the candle close, so pairs lost their history and caused a late cycle every 10 minutes. | Expiry takes the wake-up delay into account. | `test_exchange_ws_expiry.py` | PR #50, fork main, image |
| 2026-11-30 | `c1c414ca8` | ftcache | In SWR mode dry-run bots never refreshed and relied on live bots; with no live bot, series stayed behind. | Without a live bot on the same exchange and trading mode, dry-run bots refresh themselves: LOW priority, at most once per series per 60 s (`swr_dry_refresh_interval_s`). | `test_ftcache_dry_refresh.py` | PR #50, fork main, image |
| 2026-11-30 | `9ab5b8638` | ftcache | Status showed the token level left by the last burst (e.g. 26/150 while nothing was used), so the dashboard gauge stayed red. | Status and STATS use `tokens_available`, computed when read; the rate limiter itself is unchanged. | `test_ftcache_tokens_display.py` | PR #50, fork main, image |
| 2026-12-01 | `dd2ddfbf6` | rpc | FreqUI's volume chart read only downloaded 1d files: one warning per pair and an empty chart. | First version: in-memory candles first. | `test_rpc_volume_history.py` | Superseded by `86abd5d40` |
| 2026-12-03 | `b213c1afe` | websocket | After a restart, restored 1h/4h/1d series counted as fresh and were only subscribed at their next close; that close was then fetched over REST for all pairs at once (~38 rate-limited calls): 36-150 s cycles. | Keep watching series that are not due yet. Measured after the fix: 2.9 s. | `test_exchange_ws_keep_watching.py` | PR #50, image |
| 2026-12-03 | `4a156b7fb` | docs | — | `docs/FEATURES.md`: cache freshness and websocket fixes. | — | PR #50 |
| 2026-12-03 | `a80435d1e` | position guard | A dry-run bot has no exchange positions, so every fill was reported as an invariant breach, and each false alarm cost an authoritative read at CRITICAL priority on the shared rate-limit budget. | Guard disabled for dry-run bots. | `test_position_iso_guard.py` | Local branch `fix/iso-guard-dry-run`, image; not pushed |
| 2026-12-07 | `86abd5d40` | rpc | Each FreqUI visit: one "No history ... found" warning per whitelisted pair and an empty volume chart, because a running bot keeps 1d candles in memory, not on disk. | In-memory candles from the dataprovider first; disk only for the rest, without warnings. | `test_rpc_volume_history.py` | Fork main (PR #1), image |
| 2026-12-07 | `fbfeed719` | upstream backport | Freqtrade 2026.9-2026.11 fixes missing in freqtrade-ultimate. | Ported: Hyperliquid reduce-only partial fills (7fea5ea24), funding fees not overwritten (cab0ec50d, b8ca1a9fc), realized profit after zero-result partial exits (8b23256ec), entry cancel with an existing position (6f2d9f219), emergency exit without price (91aa6b6b2, 0b3ef98dc), wallet positions (5284e4d27), secret redaction (4e902c305, 0ff5765e2, 29186a9a0). | upstream tests | Branch `prep/upstream-fixes-2026.11`; for go-live |
| 2026-12-08 | `2229a0446` | websocket | The daily websocket reset (00:02) produced ~200 "Already unsubscribed" ERROR tracebacks per night. | That case is logged at debug; other errors stay ERROR. | `test_exchange_ws.py` | Branch `prep/upstream-fixes-2026.11`; for go-live |
| 2026-12-15 | `c31599de9` | ftcache | After a reboot `/tmp` keeps `ftcache-1000.sock.pid` while PIDs restart from zero; the PID is usually taken by the bot itself, so the client thought the daemon was alive and stayed on the local fallback limiter: ~25 s cycles instead of ~5 s. | Check `/proc/<pid>/cmdline` before trusting the PID file. | `test_ftcache_stale_pid.py` (7 tests) | Local branch `prep/upstream-fixes-2026.11`; not pushed |

Status terms: **PR #50** = proposed upstream
([titouannwtt/freqtrade-ultimate#50](https://github.com/titouannwtt/freqtrade-ultimate/pull/50), open);
**fork main** = merged into this fork's `main`; **image** = in the Docker image the bot runs.

## Docker images

The bot runs `freqtrade-ultimate:latest`. Fixes are added as single-file `COPY` layers on top of
the previous image; every step is tagged so it can be rolled back.

| Tag | Built | Adds | Status |
|---|---|---|---|
| `pre-ftcache-fix-20261130` | 2026-11-28 | upstream freqtrade-ultimate | base |
| `ftcache-fix-20261130` | 2026-11-30 | disk-loaded series refresh (`74deda392`) | |
| `ws-fix-20261130` | 2026-11-30 | websocket expiry, dry-run refresh, token display (`e7be6ec73`, `c1c414ca8`, `9ab5b8638`) | |
| `rpc-fix-20261202` = `backup-2026-12-03` | 2026-12-02 | volume history, first version (`dd2ddfbf6`) | |
| `backup-2026-12-03b` | 2026-12-03 | websocket keep-watching (`b213c1afe`) | |
| `backup-2026-12-07` | 2026-12-03 | dry-run position guard (`a80435d1e`) | rollback point |
| `volfix-20261208` = `latest` | 2026-12-07, live 2026-12-08 | volume history from memory (`86abd5d40`) | **running** |

## Operational changes (no code)

| Date | Change | Why |
|---|---|---|
| 2026-11-30 | ftcache data on a Docker volume | Survives container recreation |
| 2026-11-30 | NFI8 auto-update daily at 10:15 | Many commits a day; a fixed, known restart moment |
| 2026-11-30 | `.env` permissions 600 | It holds API credentials |
| 2026-12-15 | Server upgraded to 4 CPUs / 23 GB | Room for memory-capped backtests next to the bots |

## Before going live

- Build an image with `prep/upstream-fixes-2026.11` (live-relevant upstream fixes, quieter
  websocket reset, stale PID fix).
- Push and propose `a80435d1e` (dry-run guard) separately from PR #50.
