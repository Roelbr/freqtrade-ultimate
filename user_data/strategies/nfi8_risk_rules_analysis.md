# NFI8 with fixed risk rules — 2 % per trade, 20 % total

> Research note, 2026-12-04. Rules from "The 5 Crypto Risk Management Rules That Actually Work"
> (block3strategy.io/insights/the-5-crypto-risk-management-rules, 2026-05-21): max 1-2 % of capital
> at risk per trade (position size = capital x risk % / stop distance %), stop decided before entry,
> portfolio cap, smaller size when volatility rises, capital preservation first.
> **Verdict: the config-only variant enforces the rules best and is the simplest. Recommended.**

## Two findings about NFI8 itself

1. **The active system (`system_name_use = system_v4`) runs without any stop**: `system_v4_stops_enable = False`.
2. **NFI8 vetoes every `stop_loss` / `trailing_stop_loss` exit** in `confirm_trade_exit` (except a
   liquidation in backtest). A `stoploss` in the config, or a `custom_stoploss` in a subclass, is
   therefore displayed but never executed unless that veto is bypassed.

## Variants (same setup as `trend_breakout_v1_analysis.md`)

40 Hyperliquid pairs, 2025-04-01 → 2026-08-01, 10k, fee 0.045 %, 5m without 1m detail, four
4-month chunks (each restarts at 10k), equity marked to market on 4h.

- **NFI8 baseline**: live settings (`unlimited`, 6 slots, 3x, DCA/grinding on, no stop).
- **Guard (code)**: `nfi8_risk_guard.py`, subclass `NostalgiaForInfinityX8Risk`. 2 % budget per trade
  frozen at entry; stop recomputed after each fill so the whole trade (DCA included) loses <= 2 %;
  position cap = budget / max(20 %, 2.5 x ATR14 1d); rebuys clipped to that cap; entries refused when
  open budgets would exceed 20 %; risk halved after a 15 % drawdown; leverage 1x; NFI's stop veto
  bypassed for `stop_loss` / `trailing_stop_loss`.
- **Config only** (no code):

```json
{
  "stake_amount": 1000,
  "max_open_trades": 6,
  "position_adjustment_enable": false,
  "nfi_advanced_mode": true,
  "nfi_parameters": {
    "futures_mode_leverage": 1.0,
    "futures_mode_leverage_rebuy_mode": 1.0,
    "futures_mode_leverage_grind_mode": 1.0,
    "system_v4_stops_enable": true,
    "system_v4_stop_threshold_doom_futures": 0.20,
    "system_v4_stop_threshold_futures_rebuy": 0.20,
    "system_v4_stop_threshold_rapid_futures": 0.20,
    "system_v4_stop_threshold_scalp_futures": 0.20
  }
}
```

  Without DCA the first entry is the whole position, so NFI's own doom stop at 20 % of a 1000 USDC
  stake at 1x = 200 USDC = 2 % of 10k. Six slots x 2 % = 12 % <= 20 %. NFI executes its own stop,
  so the veto does not apply.

## Results

| | Total | Max DD (MTM) | Calmar | Sharpe (d) | Worst day | PF | Worst trade | Trades > 2 % of capital |
|---|---|---|---|---|---|---|---|---|
| NFI8 baseline | **+177.8 %** | -25.7 % | 4.48 | 1.63 | -25.6 % | 3.27 | -1808 USDC (12.0 % of capital) | **8** |
| Guard (code) | +20.9 % | -3.2 % | 4.82 | 1.71 | -1.8 % | 2.54 | -210 USDC (2.07 %) | 2 (2.07 %, 2.06 %) |
| **Config only** | +26.5 % | **-2.4 %** | **8.13** | **1.83** | -1.4 % | 2.83 | -153 USDC (1.48 %) | **0** |

- Both rule sets work: the worst trade drops from 12 % of capital to about 1.5-2 %, max drawdown
  from 26 % to 2-3 %, and the 20 % total cap is never binding (max 6 open trades).
- Both cost most of the return: positions are 3-6x smaller (median notional ~5-7 % of capital vs
  ~37 %, peak 193 %). That is what 2 % risk with a stop wide enough for a dip buyer implies.
- The guard's two trades at 2.06-2.07 % are stop fills a little past the stop (5m candles, fees).
- Config only wins on every risk-adjusted metric and needs no code. With a fixed stake the risk per
  trade drifts below 2 % as the account grows (~1.4 % at the end); raise `stake_amount` to 10 % of
  capital periodically to stay at 2 %.

## Follow-up: loosening 2 % / 20 % to recover return (same day)

Pre-declared trials, all reported:

| Variant | Per-trade cap | Total | Max DD (MTM) | Calmar | Worst day | Worst trade (% capital) |
|---|---|---|---|---|---|---|
| NFI8 baseline | none | +177.8 % | -25.7 % | 4.48 | -25.6 % | 12.0 % |
| V8 guard (DCA kept, 25 % stop, auto leverage 1.6x) | 8 % | +57.8 % | -11.2 % | 3.66 | -6.1 % | 5.5 % |
| V5 guard (same, 5 %) | 5 % | +37.7 % | -7.2 % | 3.75 | -3.9 % | 4.0 % |
| **S6 config only** (stake 1000 at 3x, no DCA, doom stops 0.60) | 6 % | **+78.6 %** | **-6.4 %** | **8.54** | -3.8 % | 4.3 % |
| Config only 2 % (above) | 2 % | +26.5 % | -2.4 % | 8.13 | -1.4 % | 1.5 % |

- Keeping DCA but capping it (V5, V8) cuts the tail but lowers efficiency (Calmar ~3.7 vs 4.5):
  NFI8's rebuys/grinding add return with disproportionate tail risk.
- Without DCA, efficiency doubles (Calmar ~8) and return scales almost linearly with size:
  roughly +13 % return and ~1.1 % max DD per 1 % of per-trade risk in this window. S6 beats V8 on
  return AND drawdown.
- NFI's doom threshold is a fraction of the **stake (margin)**, so the price stop is
  threshold / leverage: at 3x, 0.60 keeps the stop at 20 % of price. Using 0.20 at 3x would put it at
  6.7 %.
- Size limit at 3x: margin = 6 x stake must stay under the balance; stake ~1300 per 10k is the
  practical maximum (~8 % per trade).
- At 3x isolated, liquidation sits near -31 % while the doom stop is checked on 5m candle closes at
  -20 %: a single >31 % wick (e.g. 2025-10-10) liquidates the margin (~10 % of capital at stake 1000).
  None occurred in this backtest. 2x with threshold 0.40 and stake 1500 gives the same risk with
  liquidation near -48 %, at the cost of 90 % of the balance used as margin.

Tested (S6 2x: stake 1500, leverage 2.0 everywhere, doom thresholds 0.40):

| | Total | Max DD | Calmar | Worst day | Worst trade (% capital) |
|---|---|---|---|---|---|
| S6 3x, stake 1000, 0.60 | +78.6 % | -6.4 % | 8.54 | -3.8 % | 4.3 % |
| **S6 2x, stake 1500, 0.40** | **+79.5 %** | -6.4 % | **8.63** | -3.8 % | 4.3 % |

Same trades and same 20 % price stop, so the results are practically identical; the 2x version moves
liquidation from ~-31 % to ~-48 %, far beyond the stop. **Recommended setting.** Trade-off: 6 x 1500 =
9000 margin leaves ~900 of a 10k wallet free, so no room for another bot on the same wallet.

## Caveats

- One 16-month window, chunked; baseline NFI8 is optimistic (no 1m detail; captured wicks; bags
  closed at chunk ends). Only 7-13 stop exits per variant: the stop's cost is measured on few trades.
- Config only drops NFI8's DCA/grinding; the doom stop is evaluated on candle close, so a gap can
  overshoot 20 %. It does not implement rule 3's drawdown brake or rule 4's volatility sizing;
  the guard does.
- Validate in dry-run (3 months for this trade frequency, tips #28/#154) before real money.

## Correction: mark-to-market drawdown (2026-12-04)

The equity script skipped every order because backtest exports carry `amount`, not `filled`, so the
"MTM" drawdowns above were realized-only. Recomputed with open positions marked every 4 h:

| 2025-04 -> 2026-08 | Total | Max DD (MTM) | Calmar | Worst trade (USDC) |
|---|---|---|---|---|
| NFI8 baseline | +177.8 % | -21.1 % | 5.47 | -1808 |
| S6 2x | +79.5 % | -6.7 % | 8.21 | -458 |

Conclusions unchanged: S6 2x cuts drawdown by ~3x and the worst trade by ~4x for ~45 % of the return.

## Out-of-sample: 2026-08-05 -> 2026-12-04

Hyperliquid exposes only the last 5000 candles per timeframe (5m ~17 days), so this window uses
**Binance USDT-M futures** data for the same pair list (39 of 40; VINE is not listed on Binance),
same fee 0.00045, one run without chunking. Market: BTC -17.6 % (peak-to-trough -40.8 %).

| | Total | Max DD (MTM) | Calmar | Stop exits | Worst trade (USDC) |
|---|---|---|---|---|---|
| NFI8 baseline | **+50.8 %** | -3.9 % | 62.6 | 0 | +4 |
| S6 2x | +23.5 % | -3.7 % | 23.9 | 1 (KAITO -152) | -152 |

No tail event occurred in this window: baseline DCA rescued every dip (KAITO was rebought and closed
in profit before it fell a further 48 %), so the rules cost half the return without lowering the
drawdown. That is the insurance premium of S6; it pays off only in windows like 2025-10-10. Caveat:
different exchange and liquidity, not a 1:1 replica of the Hyperliquid bot.

## Follow-up after feedback from the NFI developer (2026-12-06, NFI X8 v18.0.388)

Feedback: keep `position_adjustment_enable: true` (disabling it turns off rebuys, grinding, the
de-risk ladder and stake_abandon: `adjust_trade_position` returns immediately); doom stops are
measured against the FIRST entry (`profit_stake < -(first_entry_cost * threshold / leverage)`,
whole-trade loss); try `bad_trade_controller_stale_min_age_days = 14` (default 100; fires only
when the trade is older than N days, >= 10 % against the first entry AND the 14-day average daily
range is < 7 %, i.e. quiet markets).

Variants on a frozen copy of v18.0.388, same pairs/fees/chunks as above:
- A: default NFI8 (DCA on, 3x, no stops, stake unlimited)
- B: S6-2x (stake 1500, DCA off, 2x, doom 0.40)
- C: A + `bad_trade_controller_stale_min_age_days: 14`
- D: DCA on, stake unlimited, 2x, doom stops 0.40 (all four), stale 14 days

| 2025-04 -> 2026-08 | Total | Max DD (MTM) | Calmar | Worst trade | Sum of losses |
|---|---|---|---|---|---|
| A default | +176.6 % | -21.2 % | 5.40 | -1793 | -7817 |
| B S6-2x | +77.5 % | -6.7 % | 7.98 | -458 | -4335 |
| C stale 14 d | +168.3 % | -19.6 % | 5.60 | -1722 | -8221 |
| **D DCA + doom 0.40 + 2x** | **+98.6 %** | **-9.5 %** | 7.07 | **-758** | -5353 |

| 2026-08-05 -> 2026-12-04 (Binance data) | Total | Max DD (MTM) | Worst trade |
|---|---|---|---|
| A default | +50.2 % | -3.9 % | +4 (no losers) |
| B S6-2x | +23.2 % | -3.7 % | -152 |
| D | +31.2 % | -2.7 % | +3 (no losers) |

- Today's NFI updates did not change the big losers (FARTCOIN -1793, HYPE -1575, VIRTUAL -1207).
- Stale 14 d (C) does not catch them: they happen in volatile markets, so the "quiet market"
  condition is never met. It closed ADA at day 14 for -935 (worse than -863 later) and cost 8 pts.
- D keeps NFI's DCA/grinding/de-risk logic and still caps losses: worst trade -758 (~7.6 % of the
  wallet). Because the doom stop counts against the first entry, rebuys make the price stop
  tighter, never the USDC loss larger. More return than B in both windows; in the calm window it
  behaves like default NFI at 2x (no losers). Cost vs B: DD -9.5 vs -6.7 %, worst trade -758 vs -458.
- Tag 173 (scalp) was the weakest signal in A: 42 trades, net -2038 USDC, and 3 of the 5 worst
  trades (scalps averaged down for 8-69 days).
