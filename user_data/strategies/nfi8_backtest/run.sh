#!/bin/bash
# Run one NFI8ExitPlus backtest chunk in the freqtrade-ultimate image, memory-capped.
#
#   ./run.sh VARIANT TIMERANGE [bn]
#   VARIANT   : D | E1 | E2 | E3 | L      (reads xp-VARIANT.json)
#   TIMERANGE : e.g. 20250401-20250801
#   bn        : use the Binance out-of-sample config/data instead of Hyperliquid
#
# Environment (defaults in brackets):
#   STRAT_DIR  dir with NostalgiaForInfinityX8.py (frozen copy, see nfi_x8_sha256.txt) + NFI8ExitPlus.py
#   HL_DATA    Hyperliquid data dir (must contain hyperliquid/futures/)   [../../data]
#   BN_DATA    Binance data dir (must contain binance/futures/)
#   OUT        results dir                                               [./out]
#
# NFI8 over 4 months x 40 pairs needs ~4-5 GB; never run it without --memory on a host with live
# bots (a full 16-month run once triggered a global OOM kill). 2 parallel runs are fine on 23 GB.
set -u
V=$1; TR=$2; MODE=${3:-hl}
HERE=$(cd "$(dirname "$0")" && pwd)
: "${STRAT_DIR:?set STRAT_DIR}"
HL_DATA=${HL_DATA:-$HERE/../../data}
OUT=${OUT:-$HERE/out}
if [ "$MODE" = bn ]; then DATA=${BN_DATA:?set BN_DATA}; BASE=/cfg/config-bn.json; TAG=OOS
else DATA=$HL_DATA; BASE=/cfg/config-bt.json; TAG=HL; fi
RUN=$OUT/${V}_${TAG}_${TR}
mkdir -p "$RUN"
docker run --rm --memory 5g --memory-swap 5g --cpus 1 \
  -v "$DATA":/freqtrade/user_data/data:ro -v "$HERE":/cfg:ro -v "$STRAT_DIR":/nfi:ro \
  -v "$RUN":/freqtrade/user_data/backtest_results \
  --entrypoint freqtrade freqtrade-ultimate:latest backtesting \
  -c $BASE -c /cfg/config-variant-d.json -c /cfg/config-nocache.json -c /cfg/xp-$V.json \
  --strategy NFI8ExitPlus --strategy-path /nfi -i 5m --fee 0.00045 --timerange "$TR" \
  --export trades --cache none > "$RUN.log" 2>&1
echo "$V $TAG $TR rc=$? $(grep -E 'Total profit %' "$RUN.log" | head -1)" | tee -a "$OUT/index.txt"
