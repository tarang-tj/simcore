#!/bin/bash
# Check the web interface in a real, headless Chrome: timeline, map and globe, play, two runs side by side.
# It makes two small coverage runs in a temporary folder, serves them, drives the page, and cleans up.
# Needs the interface bundled (cd apps/orbital-ui && npm install && npm run bundle) and Chrome installed.
# Exit 0 = every check passed; 2 = Chrome was not found, so nothing was checked.
ROOT="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
PY="${SIMCORE_PY:-$ROOT/.venv/bin/python}"
WORK="$(mktemp -d)" || exit 1
PORT="$("$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')" || exit 1
cleanup() { [ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$WORK"; }
trap cleanup EXIT
for name in pnw-walker pnw-walker-outage; do
  "$PY" -m simcore run "$ROOT/orbital/examples/$name.yaml" --out "$WORK/runs" >/dev/null || { echo "could not make the run $name"; exit 1; }
done
"$PY" -m simapi.cli --runs "$WORK/runs" --ui "$ROOT/apps/orbital-ui/site" --port "$PORT" >"$WORK/api.log" 2>&1 &
SERVER=$!
for _ in $(seq 1 50); do curl -s -o /dev/null "http://127.0.0.1:$PORT/api/runs" && break; sleep 0.2; done
# Be sure the page checked is the one served from the temporary folder: our server is alive, and the runs it
# lists are exactly the ones made above. Otherwise stop before the browser is started.
kill -0 "$SERVER" 2>/dev/null || { echo "the API did not start; see the log:"; cat "$WORK/api.log"; exit 1; }
SERVED="$(curl -s "http://127.0.0.1:$PORT/api/runs" | "$PY" -c 'import json, sys; print(" ".join(sorted(row["id"] for row in json.load(sys.stdin))))')"
MADE="$(ls "$WORK/runs" | sort | tr '\n' ' ' | sed 's/ $//')"
[ -n "$MADE" ] && [ "$SERVED" = "$MADE" ] || { echo "port $PORT is not serving the temporary runs; nothing was checked"; exit 1; }
cd "$ROOT/apps/orbital-ui" && node scripts/browser-check.mjs "http://127.0.0.1:$PORT/"
