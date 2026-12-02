#!/bin/bash
# The whole gate for the three Python packages, each step on its own so one failure cannot hide another.
# Run from anywhere: bash scripts/gate.sh   (exit 0 = every step passed)
ROOT="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
PY="${SIMCORE_PY:-$ROOT/.venv/bin/python}"  # the container sets SIMCORE_PY=python
LOG="${TMPDIR:-/tmp}/simcore-gate.log"
fail=0
step() {
  if "$@" >"$LOG" 2>&1; then echo "PASS  $pkg: ${*:2}"; else echo "FAIL  $pkg: ${*:2}"; tail -20 "$LOG"; fail=1; fi
}
for pkg in core orbital api; do
  cd "$ROOT/$pkg" || exit 1
  step "$PY" -m ruff check src tests
  step "$PY" -m ruff format --check src tests
  step "$PY" -m mypy
  step "$PY" -m pytest -q
done
exit $fail
