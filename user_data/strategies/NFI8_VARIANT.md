# NFI8 variant — overview and decision log

> **Moved (2026-12-17):** the NFI8 variant now has its own repository,
> [roelbr/nfi8-alternative](https://github.com/roelbr/nfi8-alternative), with the full decision log, the
> backtest register (BT-01 to BT-11), the studies and a journal. This branch is kept as the
> historical record; links shared earlier (e.g. on Discord) keep working.

Our own variant of [NostalgiaForInfinityX8](https://github.com/iterativv/NostalgiaForInfinity)
for Hyperliquid futures (USDC). NFI8 itself is not modified: everything is done through its
documented `nfi_parameters`, freqtrade config and one subclass (`NFI8ExitPlus`).
This file is the entry point: what runs now, why each choice was made, and how to reproduce it.

## What runs now (dry-run)

| Layer | Setting | Where |
|---|---|---|
| Strategy | `NFI8ExitPlus` (NFI8 + profit lock + ATR trailing exit), variant **E1** | `NFI8ExitPlus.py`, config key `exit_plus` |
| Risk (variant D) | DCA/grinding/de-risk on, stake `unlimited`, 6 slots, leverage 2x, doom stops 0.40 (all four), stale 14 d | `nfi8_variant_e1_config.json` |
| Pairlist | top 40 by volume + AgeFilter 60 d, PriceFilter, RangeStabilityFilter (3 d, 3-95 %); no FullTradesFilter | `nfi8_variant_e1_config.json` |
| NFI8 version | auto-updated daily at 10:15 (`tools/checkupdates.sh`, update mode "commits") | NFI repo |
| Mode | dry-run, 10k virtual wallet | `.env` |

`nfi8_variant_e1_config.json` is an exact copy of the bot's `user_data/config.json` (no secrets;
those live in `configs/exampleconfig_secret.json`, which is not in this repo).

### Deployment (NFI repo checkout `~/NostalgiaForInfinity`)

1. Copy `NFI8ExitPlus.py` next to `NostalgiaForInfinityX8.py`.
2. `docker-compose.yml`: add the volume `./NFI8ExitPlus.py:/freqtrade/NFI8ExitPlus.py:ro` and the
   argument `--strategy NFI8ExitPlus` to the `trade` command. This has to be in `docker-compose.yml`
   itself: the daily updater restarts with `docker compose -f docker-compose.yml`, which ignores
   `docker-compose.override.yml`. `.env` keeps `FREQTRADE__STRATEGY=NostalgiaForInfinityX8`
   (container name, NFI file mount and the updater depend on it; the CLI argument wins).
3. Copy `nfi8_variant_e1_config.json` to `user_data/config.json` and validate with
   `docker compose run --rm --no-deps -T freqtrade show-config` before restarting.
4. Check the log for `Using resolved strategy NFI8ExitPlus` and `NFI8ExitPlus parameters: {...}`.

Roll back: `"exit_plus": {"enabled": false}` (behaves exactly like NFI8), or remove the CLI
argument and the volume. Backups of the previous files are kept as `*.bak-YYYYMMDD-HHMM`.

## Decision log

| Date | Decision | Why | Details |
|---|---|---|---|
| 2026-12-04 | Risk rules: max ~2 % of capital per trade, 20 % total. Chose **S6-2x** (stake 1500, DCA off, 2x, doom 0.40) over plain NFI8. | NFI8 runs without any stop (`system_v4_stops_enable = False`) and vetoes config stop-losses; plain NFI8's tail (worst trade -94 %) does not fit the rules. "Less profit, but good risk management and I sleep better." | `nfi8_risk_rules_analysis.md` |
| 2026-12-05 | Exchange stop-loss (`stoploss -0.50`, `stoploss_on_exchange`, limit ratio 0.97): **not now, add at go-live**. | Backtest effect ~0 (the doom stop works); its value is protection while the bot is down (updates, reboots). | |
| 2026-12-05 | Pairlist override **without FullTradesFilter**. | With 6/6 slots full it empties the whitelist; when a slot frees, ~38 pairs x 5 timeframes were re-fetched over REST → 200-260 s cycles that delayed doom stops. | |
| 2026-12-06 | **Variant D** replaces S6-2x: DCA on, stake unlimited, 2x, doom 0.40, stale 14 d. | Feedback from the NFI developer: DCA/grinding/de-risk are part of the design; the doom stop counts the whole-trade loss against the first entry, so rebuys tighten the price stop but never raise the USDC loss. D: +98.6 % / DD -9.5 % vs S6-2x +77.5 % / -6.7 %, better out-of-sample. | `nfi8_risk_rules_analysis.md` (last section), `nfi8_variant_d_config.json` |
| 2026-12-08 | Pairlist **max top 40 by volume**. | Liquidity and stop fills; fewer small-cap pump-and-dump coins; all backtests were on 40 pairs. | |
| 2026-12-14 | **Keep top 40** (tested against top 20). | Top 20: +38 % / DD -7.8 % vs top 40: +174 % / -10.7 % (HL); top 40 won 14 of 15 Binance chunks 2022-2026. Top 20 lowers drawdown only by leaving capital idle; to lower risk, use stake/slots instead. | |
| 2026-12-15 | Do **not** freeze the NFI8 version, also not at go-live. | Wants NFI's continuous fixes. The restart window is covered by the exchange stop at go-live. | |
| 2026-12-17 | **NFI8ExitPlus E1** on top of variant D, in dry-run. | NFI8 has no profit protection (a ZEC trade at +8.7 % on stake could fall to the doom stop). Preference: fast in and out. E1 halves doom stops (15 → 8), average loss -432 → -95, DD -22 → -17 %; costs ~11 points in calm markets. | `nfi8_exit_plus_analysis.md` |

### Planned before going live

- Exchange stop-loss as safety net (see 2026-12-05), DB backups and a down-alert.
- Budget: max 1000 USD, phase 1 = 500 USD, phase 2 after 4-6 weeks / ~30 trades if criteria are
  met; evaluate at -20 %, pause entries at -30 % of the deposit.
- Tag 120 (grind mode) is not covered by the doom stops; drop it at go-live unless NFI fixes it.
- More capital on E1 only after months of dry-run in which live exits match the backtest.

## Reproducing the backtests

`nfi8_backtest/` holds everything for the 2026-12-17 comparison:

| File | Purpose |
|---|---|
| `config-bt.json` | Hyperliquid base config: 40 static pairs, 6 slots, 10k, unlimited stake |
| `config-bn.json` | Same 40 coins on Binance (USDT) for out-of-sample |
| `config-variant-d.json` | Variant D `nfi_parameters` |
| `config-nocache.json` | Turns the shared OHLCV cache off for backtests |
| `xp-D/E1/E2/E3/L.json` | `exit_plus` settings per variant (D = disabled) |
| `nfi_x8_sha256.txt` | sha256 of the NFI8 file used (v18.1.77) |
| `run.sh`, `run_all.sh` | Memory-capped docker runs (one chunk / everything) |
| `analyze.py` | Summary per variant: chunk returns, MTM drawdown, exit mix |
| `results/` | The output used in the analysis |

```bash
cd user_data/strategies/nfi8_backtest
mkdir -p /path/strat && cp ../NFI8ExitPlus.py /path/strat/
cp <NFI repo at v18.1.77>/NostalgiaForInfinityX8.py /path/strat/   # check sha256
# Binance OOS data (once): freqtrade download-data -c config-bn.json --timeframes 5m 15m 1h 4h 1d \
#   --timerange 20260601- --trading-mode futures --datadir <BN_DATA>/binance
STRAT_DIR=/path/strat HL_DATA=<dir with hyperliquid/futures> BN_DATA=<dir with binance/futures> ./run_all.sh
```

Never run NFI8 backtests without `--memory` on the host with the live bots (once triggered a
global OOM kill). Each 4-month chunk needs ~4-5 GB; two in parallel is safe on 23 GB.

## Files

| File | What |
|---|---|
| `NFI8_VARIANT.md` | This overview |
| `NFI8ExitPlus.py` | The subclass that runs now |
| `nfi8_variant_e1_config.json` | Live config (variant D + `exit_plus` E1) |
| `nfi8_variant_d_config.json` | Previous live config (variant D) |
| `nfi8_s6_2x_config.json` | Earlier config (S6-2x) |
| `nfi8_exit_plus_analysis.md` | Profit lock / ATR trail study (2026-12-17) |
| `nfi8_risk_rules_analysis.md` | Risk rules, S6, variant D studies (2026-12-04 → 06) |
| `nfi8_risk_guard.py` | Code-based risk guard that was tested and not chosen |
| `nfi8-discord-post.md` | Write-up shared on the NFI Discord |
