===== PART 1/4 =====
**NFI X8 with a real stop: keeping most of the edge, capping the disasters**

NFI X8 is an excellent strategy. It picks its entries carefully, adapts to the market, and its exit logic is well thought out. In backtests the large majority of trades close in profit.

The one thing that bothered me: NFI8 has no stop loss by default. On rare occasions that turns a single trade into a heavy loss. It keeps averaging down (DCA/rebuys) into a coin that does not come back, sometimes for weeks. A handful of those trades can eat months of small wins.

So I worked with Claude (Anthropic's AI assistant) to find settings that keep as much of NFI8's profitability as possible, but add proper risk management and prevent the big losses. No code changes: it is all done in `config.json` with NFI's own parameters.

**What did NOT work (useful to know):**
• Putting a normal `"stoploss"` in your config does nothing. NFI8's `confirm_trade_exit` cancels every `stop_loss` exit, so the stop is silently ignored.
• Strict "2 % risk per trade" rules worked, but cut returns too much (+26 % instead of +178 % over 16 months).
• Capping the DCA instead of disabling it was less efficient than simply turning DCA off.

The settings below are what came out on top.

===== PART 2/4 =====
**The settings ("S6-2x")**

```json
"stake_amount": 1500,              // ~15 % of a 10k wallet
"max_open_trades": 6,
"position_adjustment_enable": false,   // no DCA / rebuys / grinding
"nfi_advanced_mode": true,         // required for system_v4_* overrides
"nfi_parameters": {
  "futures_mode_leverage": 2.0,
  "futures_mode_leverage_rebuy_mode": 2.0,
  "futures_mode_leverage_grind_mode": 2.0,
  "system_v4_stops_enable": true,
  "system_v4_stop_threshold_doom_futures": 0.40,
  "system_v4_stop_threshold_futures_rebuy": 0.40,
  "system_v4_stop_threshold_rapid_futures": 0.40,
  "system_v4_stop_threshold_scalp_futures": 0.40
}
```

**How it works**
• NFI's "doom" stops already exist but are switched off in system v4. This turns them on.
• The threshold is a fraction of the *stake*, so the price stop = threshold ÷ leverage. 0.40 at 2x = exit after a **20 % move against you**.
• With no DCA, a losing trade cannot grow. Max loss per trade ≈ 40 % of 1500 = **~600 USDC, about 6 % of the wallet**. NFI often uses a smaller stake on some signals, so many stops cost less.
• 2x instead of 3x keeps liquidation ~38–48 % away (pair dependent), far beyond the 20 % stop.

Full config with comments is attached.

===== PART 3/4 =====
**Backtest results**
Hyperliquid futures, Apr 2025 – Jul 2026 (16 months), 40 high-volume pairs, 10,000 USDC, 6 slots, 5m, fee 0.045 %, NFI X8 v18.0.37x. BTC fell 24 % in that window (−53 % peak to trough).

```
                     Default NFI8    S6-2x
Total return           +177.8 %     +79.5 %
Max drawdown (MTM)      -21.1 %      -6.7 %
Calmar (CAGR/max DD)      5.5          8.2
Worst single trade    -1,808 USDC   -458 USDC
Sum of all losses     -7,846 USDC  -4,335 USDC
```

**The worst trades, side by side** (USDC)
```
Trade            Default NFI8 (3x, DCA)        S6-2x (2x, no DCA)
FARTCOIN Jul-25  12 entries, 8 days:  -1,808   stopped day 5:    -441
HYPE     Oct-25  16 entries, 31 days: -1,577   stopped day 5:    -458
VIRTUAL  Jul-25   7 entries, 9 days:  -1,217   stopped day 2:    -450
ADA      May-25  38 entries, 69 days:   -863   stopped day 13:   -432
ZRO short Feb-26 liquidated:            -412   stopped:          -240
SUI      Dec-25  12 entries, 43 days:   -673   closed in profit: +151
JUP      Feb-26  27 entries, 54 days:   -310   stopped day 6:    -450
```
JUP shows the stop is not free: sometimes NFI would have recovered and the stop locks in a bigger loss.

===== PART 4/4 =====
**Trade-offs, honestly**
• You give up roughly half the return. Out-of-sample (Aug–Dec 2026, Binance data for the same pairs) there was no blow-up event: default NFI8 made +50.8 %, S6-2x +23.5 %, with the same drawdown (~4 %). In calm periods the stop is pure insurance premium. It pays off when things go really wrong.
• Backtests are optimistic: no 1m data, one test window, and the worst default trades (FARTCOIN, HYPE, VIRTUAL, ADA, JUP) were still open at the end of a 4-month test block and were closed there. They might have recovered later, or lost more.
• The doom stop is checked by the bot on each 5m candle close. It is not an order on the exchange, so a very fast move can overshoot it, and it does nothing while your bot is down. Freqtrade's `stoploss_on_exchange` can be added as a backstop for live trading.
• Scale `stake_amount` to ~15 % of your own wallet.

I'm running this in dry-run on Hyperliquid since early December. I'll report back after a few months.

**Bonus tip (Hyperliquid):** `FullTradesFilter` in the default pairlist empties the whitelist when all slots are full. When a slot frees up, the bot re-downloads ~40 pairs and was unresponsive for 3–4 minutes, stops included. The attached config uses the same pairlist without it.

Details, all variants and analysis: https://github.com/roelbr/freqtrade-ultimate/blob/research/nfi8-risk-rules/user_data/strategies/nfi8_risk_rules_analysis.md

Not financial advice. Feedback very welcome!
