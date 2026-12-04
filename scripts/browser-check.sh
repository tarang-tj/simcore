#!/bin/bash
# Check the web interface in a real, headless Chrome: what the three-dimensional scene draws against the API,
# its clock, the day strip, the three tabs, two runs on one clock, the flat view in a browser that draws in
# software or has no WebGL, and a runs folder with one run only.
# It makes three small coverage runs in a temporary folder, serves them (and one of them alone on a second
# port), drives the page, and cleans up.
# Needs the interface bundled (cd apps/orbital-ui && npm install && npm run bundle) and Chrome installed.
# Exit 0 = every check passed; 2 = Chrome was not found, so nothing was checked.
ROOT="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
PY="${SIMCORE_PY:-$ROOT/.venv/bin/python}"
WORK="$(mktemp -d)" || exit 1
free_port() { "$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
PORT="$(free_port)" || exit 1
ONE="$(free_port)" || exit 1
cleanup() { [ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; [ -n "$SINGLE" ] && kill "$SINGLE" 2>/dev/null; rm -rf "$WORK"; }
trap cleanup EXIT
# A third run that differs from the other two in everything the page shows: a two-day study (the picture is its
# first day), one satellite in ten dead, and plane 2 arriving after the day shown. Its longest gap, its sky and
# its number of runs are all different, so the page showing one run's numbers or sky under another's name fails.
"$PY" - "$ROOT/orbital/examples/pnw-walker.yaml" "$WORK/late.yaml" <<'EOF' || { echo "could not write the third scenario"; exit 1; }
import sys
text = open(sys.argv[1], encoding="utf-8").read()
for old, new in [
    ("name: Pacific Northwest coverage, Walker 24/4/1 at 550 km", "name: Two days, one satellite in ten dead, plane 2 a day and a half late"),
    ("  days: 1\n", "  days: 2\n"),
    ("  runs: 30\n", "  runs: 12\n"),
    ("      min_elevation_deg: 10.0\nassumptions:\n", "      min_elevation_deg: 10.0\n    - name: Bothell, Washington (approximate position)\n      lat_deg: 45.52\n      lon_deg: -122.68\n      alt_m: 15.0\n      min_elevation_deg: 10.0\nassumptions:\n"),
    ("assumptions:\n", "  risk:\n    failure_fraction: 0.1\n    launch_delay:\n      plane: 2\n      days: 1.5\nassumptions:\n"),
]:
    assert text.count(old) == 1, f"the example no longer holds {old!r}"
    text = text.replace(old, new)
open(sys.argv[2], "w", encoding="utf-8").write(text)
EOF
# The plain walker run is made last: the page opens on the newest run, and that one has sight lines all day.
for scenario in "$WORK/late.yaml" "$ROOT/orbital/examples/pnw-walker-outage.yaml" "$ROOT/orbital/examples/pnw-walker.yaml"; do
  "$PY" -m simcore run "$scenario" --out "$WORK/runs" >/dev/null || { echo "could not make the run from $scenario"; exit 1; }
  sleep 1 # run folders are named by the second, and their order is the order the page lists them in
done
"$PY" -m simcore run "$ROOT/orbital/examples/pnw-walker.yaml" --out "$WORK/one" >/dev/null || { echo "could not make the single run"; exit 1; }
"$PY" -m simapi.cli --runs "$WORK/runs" --ui "$ROOT/apps/orbital-ui/site" --port "$PORT" >"$WORK/api.log" 2>&1 &
SERVER=$!
"$PY" -m simapi.cli --runs "$WORK/one" --ui "$ROOT/apps/orbital-ui/site" --port "$ONE" >"$WORK/one.log" 2>&1 &
SINGLE=$!
for port in "$PORT" "$ONE"; do
  for _ in $(seq 1 50); do curl -s -o /dev/null "http://127.0.0.1:$port/api/runs" && break; sleep 0.2; done
done
# Be sure the pages checked are the ones served from the temporary folders: our servers are alive, and the runs
# they list are exactly the ones made above. Otherwise stop before the browser is started.
served() { curl -s "http://127.0.0.1:$1/api/runs" | "$PY" -c 'import json, sys; print(" ".join(sorted(row["id"] for row in json.load(sys.stdin))))'; }
made() { ls "$1" | sort | tr '\n' ' ' | sed 's/ $//'; }
kill -0 "$SERVER" 2>/dev/null || { echo "the API did not start; see the log:"; cat "$WORK/api.log"; exit 1; }
kill -0 "$SINGLE" 2>/dev/null || { echo "the second API did not start; see the log:"; cat "$WORK/one.log"; exit 1; }
[ -n "$(made "$WORK/runs")" ] && [ "$(served "$PORT")" = "$(made "$WORK/runs")" ] || { echo "port $PORT is not serving the temporary runs; nothing was checked"; exit 1; }
[ -n "$(made "$WORK/one")" ] && [ "$(served "$ONE")" = "$(made "$WORK/one")" ] || { echo "port $ONE is not serving the single temporary run; nothing was checked"; exit 1; }
cd "$ROOT/apps/orbital-ui" && node scripts/browser-check.mjs "http://127.0.0.1:$PORT/" "http://127.0.0.1:$ONE/"
