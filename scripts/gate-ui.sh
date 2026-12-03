#!/bin/bash
# The gate for the web interface: types, bundle, the license of every installed package, and the page driven in a real browser.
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
# The page itself, driven in a real headless Chrome. Exit 2 means Chrome was not found: say so, do not pass it off.
bash "$ROOT/scripts/browser-check.sh" >"$LOG" 2>&1
case $? in
  0) echo "PASS  ui: browser check ($(grep -c '^  ok ' "$LOG") checks in headless Chrome)" ;;
  2) echo "SKIP  ui: browser check NOT RUN, no Chrome found (set CHROME_BIN). The page is unverified." ;;
  *) echo "FAIL  ui: browser check"; tail -20 "$LOG"; fail=1 ;;
esac
exit $fail
