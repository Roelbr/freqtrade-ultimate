# ftcache: candles missing inside a cached series

## Problem

`compute_gaps()` compared a request with the first and last cached candle only. When two
blocks were cached without the candles in between, the series was served as complete for
ever, with a hole. Freqtrade fills such a hole with flat candles without volume, which
distorts RSI, CMF and every other informative indicator near it.

How a hole appears on a Hyperliquid bot, live or dry-run (`Hyperliquid.get_funding_fees()`
always calculates the fees itself, as the exchange has no endpoint wired for them):

1. the bot lives on websocket candles, so the cached 1h series stops being refreshed;
2. a trade opens and `_fetch_and_calculate_funding_fees()` asks for 1h candles since the
   open date (Hyperliquid uses the futures candles as mark price, hence the same series);
3. only that block is fetched and merged behind the old tail.

Measured on a running bot (2026-12-18): 13 of 425 persisted series had holes, all 1h, up to
131 candles. Any chunk that fails in the middle of a long fetch has the same effect.

## Fix

- `store.CandleSeries.holes`: ranges skipped by a merge. Persisted in `.meta.json`.
- `compute_gaps(holes=...)` / `daemon._handle_fetch`: the holes inside the requested window
  are fetched, and only those. A series with a hole in that window is never served stale:
  a bot loads its history once, then lives on the websocket and would keep the hole.
- A range is asked once: candles the exchange does not have (no trade) are not asked again.
- Such a refetch no longer sets `earliest_available_ts`, which would cut the older history.
- Meta files written before the fix have no `holes`: the series is scanned when loaded.

`funding_rate` series are not tracked: they are off the timeframe grid and only read from
the open date of the trade.

## Operations

The cache heals itself after a daemon restart. The bot has its own copy of the candles
(`<datadir>/klines_cache/<exchange>_<mode>.pkl`, restored at startup), in which old holes
are already filled with flat candles. To heal it as well: stop the bot, delete that file
once, start the bot. The first cycle is slower, as the history is read from the cache again.
