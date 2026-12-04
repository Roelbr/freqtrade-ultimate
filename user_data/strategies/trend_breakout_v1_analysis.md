# Trend Breakout v1 — portfolio test next to NFI8

> Research note, 2026-12-04. Verdict: **do not deploy.** The bot is uncorrelated with NFI8
> (that part worked) but has negative expectancy, so every allocation to it lowers the
> portfolio's return without lowering its drawdown in a meaningful way.

## Question

Does a trend-following bot add value next to the NostalgiaForInfinityX8 bot (long-biased
dip buying with DCA, Hyperliquid futures, 3x)? The hypothesis: NFI8 suffers in slow,
persistent declines; a breakout trend-follower earns in exactly those markets.

## Strategy (fixed rules, not hyperopted)

| | |
|---|---|
| Timeframe | 4h, long and short, 2x leverage, no DCA, no ROI |
| Entry | close beyond the 20-candle Donchian channel, same side of EMA200 (4h), BTC 1d on the same side of its SMA50, 30-day return vs BTC on the same side |
| Exit | close through the opposite 10-candle Donchian channel (indicator exit, no native trailing) |
| Stop | fixed at 2.5 x ATR14 from entry, capped at the static -30 % (account) backstop |

## Setup

- Data: Hyperliquid futures from the repo bundle, 2025-04-01 → 2026-08-01 (16 months; 5m data
  starts 2025-03-14, the bundle ends 2026-08-05).
- Universe: same 40 pairs for both bots, the top 40 by quote volume in **2025-03-15 → 2025-04-15**
  (start of the window, not the whole window, to avoid survivorship bias), NFI blacklist applied,
  full 5m coverage required. BTC is in the list but the trend bot never trades it (relative strength 0).
- Both bots: 10k USDC, `stake_amount: unlimited`, `max_open_trades: 6`, `tradable_balance_ratio: 0.99`
  (NFI8's live settings), fee 0.045 %, funding from the bundle.
- NFI8: 5m, default parameters (`nfix8-profit_max-NFI8-hyperliquid-USDC.json` is `{}`).
  **No 1m data, so no `--timeframe-detail 1m`: NFI8's DCA fills are optimistic.**
- Trend: 4h with `--timeframe-detail 5m`.
- NFI8 does not fit in memory over 16 months x 40 pairs on this 2-CPU / 12 GB host (8.3 GB RSS,
  global OOM kill). Both bots were therefore run in **four 4-month chunks** (each starts at 10k and
  force-exits open trades at the chunk end), and PnL is summed across chunks. Run backtests on this
  host with `docker run --memory 5g` so an OOM can never take a live bot down.
- Equity is marked to market on a 4h grid (open positions valued at the 4h close, rebuilt from the
  filled orders, so DCA and partial exits are included).

## All trials (Lopez de Prado's 3rd law)

| # | Change | Result (continuous run, 2025-04-01 → 2026-08-01) |
|---|---|---|
| 1 | initial version | -63.1 %, max DD 79 %, 503 trades, PF 0.80, worst trade -53 % |
| 2 | **bug fix**: after a crash candle the ATR stop replaced the -30 % backstop with a wider stop (Freqtrade accepts a looser stop on the first `after_fill` call); now capped | -62.2 %, max DD 78 %, PF 0.80, worst trade -30.2 % |

No parameter was tuned. Trial 2 is the version in this directory.

## Results (chunked runs, summed)

| Allocation | Total | CAGR | Max DD (MTM) | Calmar | Sharpe (daily) |
|---|---|---|---|---|---|
| NFI 100 / Trend 0 | +177.8 % | 115 % | -25.7 % | 4.48 | 1.63 |
| NFI 85 / Trend 15 | +137.8 % | 92 % | -23.8 % | 3.85 | 1.46 |
| NFI 70 / Trend 30 | +97.8 % | 67 % | -24.9 % | 2.68 | 1.23 |
| NFI 50 / Trend 50 | +44.4 % | 32 % | -34.5 % | 0.92 | 0.78 |
| Trend only | -88.9 % (sum of 4 chunks) | | n/a* | | |
| BTC buy & hold | -23.8 % | | -53.5 % | | |
| Equal-weight basket of the 40 pairs | -38.7 % | | -71.7 % | | |

\* Each chunk restarts at 10k, so summed trend losses exceed 10k; drawdown is meaningless for that row.

Per bot:

| | Trades | Win % | Profit factor | Worst trade |
|---|---|---|---|---|
| NFI8 | 258 | 96.1 % | 3.27 | **-94.5 % (ZRO)** |
| Trend | 513 | 36.3 % | 0.82 | -30.2 % |

Trend per chunk: -29.0 %, -34.9 %, -25.0 %, -0.1 %. It lost in every chunk.

## What the numbers say

1. **The diversification property is real.** Correlation of PnL NFI vs trend: daily -0.04,
   weekly +0.07. The trend bot made money in some of the sharpest BTC declines
   (2025-11: +2.1k with BTC -17 %; 2026-02: +2.7k with BTC -15 %).
2. **It does not hedge NFI8 when NFI8 hurts.** In NFI8's 7 losing weeks the trend bot lost too
   (avg -318 USDC/week). Uncorrelated is not the same as a hedge.
3. **Negative expectancy dominates.** PF 0.82 after fees and funding. The 2.5 x ATR stop on 4h
   altcoin candles is ~7 % price, ~15 % of the stake at 2x; 138 stops cost more than the
   Donchian exits earned. Adding any weight of it reduces return; the 15 % allocation shaves
   2 points off max DD at the cost of 40 points of return.
4. **In this window NFI8 did not suffer the scenario that motivated the test.** BTC fell 24 % and the
   basket 39 %, yet NFI8 made money in most bear months (2026-06: +3.8k with BTC -20 %), largely
   from its short side and fast scalps.
5. **NFI8's real risk is in its tail, not its regime.** 96 % win rate with a -94.5 % worst trade
   is the negative-skew profile from tips #133/#117. NFI8's backtest is also optimistic (no 1m
   detail, wicks captured, chunk resets hide multi-month bags). Capping that tail
   (per-trade loss cap, lower `tradable_balance_ratio` before going live) is worth more than
   a second bot.

## If trend following is revisited

Do not tune v1 on this window. A next attempt should change the design, and be judged out of
sample (4h data goes back to 2022-12 for ~15 pairs):

- risk-based sizing (fixed % of equity at the stop) instead of `unlimited / 6`;
- a slower system (1d candles, 55/20 Donchian) on the most liquid coins only, where crypto
  trends are cleaner than on 4h memecoins;
- the 90-day momentum baseline from tips #136 as the bar it must beat.
