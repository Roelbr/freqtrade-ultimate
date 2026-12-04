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

## Caveats

- One 16-month window, chunked; baseline NFI8 is optimistic (no 1m detail; captured wicks; bags
  closed at chunk ends). Only 7-13 stop exits per variant: the stop's cost is measured on few trades.
- Config only drops NFI8's DCA/grinding; the doom stop is evaluated on candle close, so a gap can
  overshoot 20 %. It does not implement rule 3's drawdown brake or rule 4's volatility sizing;
  the guard does.
- Validate in dry-run (3 months for this trade frequency, tips #28/#154) before real money.
