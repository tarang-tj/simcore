#!/bin/bash
# The gate for the web interface: types, bundle, and the license of every installed package.
# Needs Node 22 and the packages installed (cd apps/orbital-ui && npm install).
# Run from anywhere: bash scripts/gate-ui.sh   (exit 0 = every step passed)
ROOT="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
cd "$ROOT/apps/orbital-ui" || exit 1
LOG="${TMPDIR:-/tmp}/simcore-gate-ui.log"
fail=0
step() {
  if "$@" >"$LOG" 2>&1; then echo "PASS  ui: $*"; else echo "FAIL  ui: $*"; tail -20 "$LOG"; fail=1; fi
}
step npm run typecheck
step npm run bundle
step npm run licenses
exit $fail
