#!/bin/bash
# Reproduce the exit-plus comparison (2026-12-17): 5 variants x 4 HL chunks, then Binance OOS.
# Same env vars as run.sh. Takes ~1.5 h with 2 runs in parallel.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
for V in D E1 E2 E3 L; do
  for TR in 20250401-20250801 20250801-20251201 20251201-20260401 20260401-20260805; do echo "$V $TR"; done
done | xargs -P2 -L1 "$HERE/run.sh"
for V in D E1 E2 E3 L; do echo "$V 20260805-20261217 bn"; done | xargs -P2 -L1 "$HERE/run.sh"
OUT=${OUT:-$HERE/out}
# Summary tables (analyze.py runs inside the image: it needs pandas + pyarrow)
docker run --rm --memory 3g --entrypoint python3 -v "$HERE":/bt:ro -v "$OUT":/res:ro \
  -v "${HL_DATA:-$HERE/../../data}/hyperliquid/futures":/data:ro freqtrade-ultimate:latest \
  /bt/analyze.py /res /data HL D,E1,E2,E3,L
docker run --rm --memory 3g --entrypoint python3 -v "$HERE":/bt:ro -v "$OUT":/res:ro \
  -v "$BN_DATA/binance/futures":/data:ro freqtrade-ultimate:latest \
  /bt/analyze.py /res /data OOS D,E1,E2,E3,L
