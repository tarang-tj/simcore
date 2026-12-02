#!/bin/bash
# Run the risk set (the year baseline and its six broken cases, then the one-day station outage pair)
# and put each group side by side.
# Run from anywhere: bash scripts/risk_report.sh [output folder]   (default: runs/risk)
# Takes several minutes: seven studies of 30 runs, each 13 simulated days, and two of one day.
ROOT="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
PY="${SIMCORE_PY:-$ROOT/.venv/bin/python}"
OUT="${1:-$ROOT/runs/risk}"
CASES="baseline fail-01 fail-05 fail-10 delay-030 delay-090 delay-180"
mkdir -p "$OUT" || exit 1
folders=()
for case in $CASES; do
  echo "running $case ..."
  saved="$("$PY" -m simcore run "$ROOT/orbital/examples/risk/$case.yaml" --out "$OUT" | sed -n 's/^saved to //p')"
  if [ -z "$saved" ]; then echo "FAILED: $case did not finish; nothing was compared"; exit 1; fi
  folders+=("$saved")
done
"$PY" -m simcore compare "${folders[@]}" --out "$OUT/compare.html" || exit 1

# A station outage lasts hours, so it is run on one unsampled day, against the one-day example.
pair=()
for file in pnw-walker pnw-walker-outage; do
  echo "running $file ..."
  saved="$("$PY" -m simcore run "$ROOT/orbital/examples/$file.yaml" --out "$OUT" | sed -n 's/^saved to //p')"
  if [ -z "$saved" ]; then echo "FAILED: $file did not finish; nothing was compared"; exit 1; fi
  pair+=("$saved")
done
"$PY" -m simcore compare "${pair[@]}" --out "$OUT/compare-outage.html" || exit 1
