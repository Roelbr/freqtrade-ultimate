# NFI8ExitPlus — profit lock + ATR trailing exit on top of variant D

> Research note, 2026-12-17. NFI X8 v18.1.77 (frozen copy, sha256 in
> `nfi8_backtest/nfi_x8_sha256.txt`), freqtrade-ultimate 2026.6.
> **Decision: variant E1, in dry-run since 2026-12-17 17:07 UTC.**

## Why

A ZEC long (tag 141, "top coins" mode, 2x) reached +4.4 % price (+8.7 % on stake) and was then
closed by hand at +3.2 %. Reading the code showed that NFI8 has **no profit protection** at all:

- `trailing_stop = False`, and `confirm_trade_exit` vetoes `stop_loss` / `trailing_stop_loss`
  exits, so freqtrade's own trailing stop cannot be used.
- The mode exits (`long_exit_main`, `long_exit_signals`, `long_exit_williams_r`, `long_exit_dec`)
  only sell while in profit, on an RSI dip (e.g. RSI14 < 32 at 3-4 % profit above EMA200) or on an
  overbought spike (RSI14 > 84-88).
- `mark_profit_target` only remembers an exit signal that already fired; it never locks in a high.
- Below ~break-even only DCA/grinding, the de-risk ladder and the doom stop remain.

So a trade that was +8.7 % on stake can ride all the way down to the doom stop (-40 % of the first
entry's margin, ~-20 % price at 2x). On recent ZEC data a simulation of the tag-141 rules put about
16 % of the paths from that position into the doom stop. The user's preference: **fast in and out,
take profit once the rise stops, leave room for normal fluctuation.**

## Design (`NFI8ExitPlus.py`)

A subclass; every NFI8 exit, the doom stops and DCA stay as they are. Three rules are checked first
in `custom_exit`:

1. **Activation** — the trade is "armed" once the best closed 5m candle since the *last* entry is
   `activation` above the average entry (price move, unleveraged).
2. **ATR trail** — an armed trade exits when a closed 5m candle is `atr_mult x ATR(14, 1h)` below
   that best close. The distance is clamped to `[min_trail, max_trail]` and multiplied by `tighten`
   once the best close is `2 x activation` in profit (volatile coin = more room; big winner =
   tighter).
3. **Profit lock** — an armed trade also exits when profit falls back to `floor`, so a trade that
   was in profit does not turn into a loss (except for a gap between two candles).

Choices and the reasons behind them:

| Choice | Why |
|---|---|
| Subclass, not a patch of NFI8 | NFI8 auto-updates daily; the subclass survives updates and can be switched off with `"enabled": false`. |
| `custom_exit`, not `custom_stoploss` / trailing stop | NFI8 vetoes stop-loss exits; a custom exit reason passes `confirm_trade_exit`. |
| Only **closed** 5m candles | Live (decision at candle close, order right after) and backtest (decision on the previous candle, fill at the next open) then see the same signal. Intra-candle highs would make a trailing stop look far better in backtest than live. |
| ATR on **1h** | 5m ATR is noise-level; 1h ATR reflects the coin's normal swing, giving room for "some fluctuation". |
| Reset after every entry fill | A DCA/grind fill lowers the average entry; an old high must not count as profit against it. Version 1 lacked this and sold DCA'd losers through the "lock" (99 lock exits, net -3298 USDC). Fixed before the results below. |
| Rebuild from the dataframe on first sight | After a restart the best close is recomputed from candles since the last entry; no state file needed. |
| Shorts mirrored | NFI8 trades both sides. |

## Test setup

- Base: variant D (`nfi8_backtest/config-variant-d.json`: DCA on, unlimited stake, 6 slots, 2x,
  doom 0.40, stale 14), static list of 40 Hyperliquid pairs (`config-bt.json`), 10k start, fee
  0.045 %, 5m candles (no 1m data available), four 4-month chunks that each restart at 10k.
- In-sample: Hyperliquid data 2025-04-01 → 2026-08-05. Out-of-sample: Binance futures data
  2026-08-05 → 2026-12-17 (`config-bn.json`, same 40 coins in USDT; ZEC not included). The
  out-of-sample window was not used to choose; E1 and E2 were named as candidates before it ran.
- Drawdown: equity marked to market on a 1h grid (`analyze.py`).
- Variants (`xp-*.json`, all percentages are price moves; x2 on stake at 2x leverage):

| | activation | trail | clamp | tighten | floor |
|---|---|---|---|---|---|
| D | — (NFI8 unchanged) | | | | |
| E1 fast | 1 % | 1.5 x ATR1h | 0.5-2 % | 0.6 | +0.3 % |
| E2 medium | 2 % | 2 x ATR1h | 0.75-3 % | 0.6 | +0.5 % |
| E3 wide | 3 % | 3 x ATR1h | 1-4 % | 0.6 | +1 % |
| L lock only | 4 % | — | — | — | +1 % |

## Results

Hyperliquid 2025-04 → 2026-08 (sum of the four chunk returns):

| Variant | Return | Max DD (MTM) | Trades | Win % | PF | Avg loss | Worst | Doom stops | Median duration |
|---|---|---|---|---|---|---|---|---|---|
| D | +80.6 % | -22.3 % | 329 | 93.6 | 1.89 | -432 | -950 | 15 | 4.4 h |
| **E1** | +103.6 % | -17.2 % | 360 | 85.0 | **3.02** | **-95** | -631 | **8** | **2.4 h** |
| E2 | +105.3 % | -16.8 % | 353 | 93.5 | 2.40 | -328 | -764 | 13 | 4.2 h |
| E3 | +99.6 % | -16.9 % | 350 | 94.3 | 2.20 | -416 | -758 | 15 | 4.5 h |
| L | +102.1 % | -16.9 % | 346 | 94.5 | 2.24 | -433 | -768 | 15 | 4.5 h |

Per chunk: D [20.3, 63.0, -12.3, 9.5], E1 [13.4, 72.7, 16.9, 0.6], E2 [23.6, 69.2, 3.2, 9.4].

Binance out-of-sample 2026-08-05 → 2026-12-17 (a calm window: D had no losing trade):

| D | E1 | E2 | E3 | L |
|---|---|---|---|---|
| +55.3 % | +43.8 % | +52.9 % | +55.3 % | +55.3 % |

Max DD -5.8 to -6.1 % for all. E1 worst trade -18 USDC.

Full tables: `nfi8_backtest/results/`.

## What the numbers say (and do not say)

- **The exits are insurance.** In the window with tail events they lower the drawdown (-22 → -17 %)
  and the average loss; in a calm window they cost return (E1 -11.5 points, E2 -2.4).
- **Most doom stops are not caught by any profit rule.** Of D's 17 biggest losers, 9 never reached
  +1 % price and only 1 reached +3 %. Doom trades usually go wrong straight from entry. E1 halves
  the doom stops (15 → 8) because its 1 % activation catches the "slightly up, then down" trades;
  the wider variants barely change them.
- **A large part of the return difference is path noise.** L changed only 13 exits but gained
  +21 points: an earlier exit shifts which signals get a slot later. Trust the per-trade metrics
  (avg loss, PF, doom count, DD) more than the total.
- **More trades? No.** E1 has 9 % more trades. Slots are full < 1 % of the time, so entries are
  limited by NFI8's signals, not by exits; E1 just re-enters a pair sooner. With E1 capital is idle
  68 % of the time (D: 31 %).
- NFI version drift: on v18.0.388 variant D gave +98.6 % / DD -9.5 % (4h MTM grid), on v18.1.37
  +117 % / -16 %, on v18.1.77 +80.6 % / -22.3 % (1h grid). Compare variants only within one run.

## Decision

The user chose **E1**: faster in and out, fewest doom stops, smallest losses; it fits the stated
preference, and the user wants to put more capital on this variant later because of its loss
profile. Accepted cost: ~11 points less return than D in calm markets, win rate 85 % instead of
~94 %. My recommendation had been E2 (balanced); E1 is a defensible choice.

Before increasing capital: several months of dry-run with E1, compare live exits with the
backtest (`exit_xp_trail` / `exit_xp_lock` share, average loss, doom count), and test a larger
stake per trade separately.

## Caveats

- No 1m data: fills at the next 5m open. Live exits happen seconds after the candle close, so this
  is close, but a gap between two candles can still turn a lock exit into a small loss.
- Static 40-pair list, not a point-in-time volume ranking; open trades are force-closed at each
  chunk end (affects all variants).
- Binance volume differs from Hyperliquid, so NFI's volume indicators pick different entries;
  use Binance only to compare variants with each other.
- The live bot runs whatever NFI8 version the daily update installs, not v18.1.77. If NFI8 changes
  `custom_exit`'s signature, the subclass breaks: check the log after updates.
