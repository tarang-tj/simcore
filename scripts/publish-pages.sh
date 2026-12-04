#!/bin/bash
# Build a published copy of the orbital page: the page, and the local API's answers for one runs folder saved
# beside it (scripts/export-static.py). The copy is written to the folder given, ready for GitHub Pages.
#   bash scripts/publish-pages.sh <runs folder> <out folder>
# Nothing is pushed; the caller does that.
ROOT="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
RUNS="$1"; OUT="$2"
[ -d "$RUNS" ] && [ -n "$OUT" ] || { echo "usage: bash scripts/publish-pages.sh <runs folder> <out folder>"; exit 2; }
PY="$ROOT/.venv/bin/python"
PORT="$("$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')" || exit 1
"$PY" -m simapi.cli --runs "$RUNS" --port "$PORT" >/dev/null 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null' EXIT
for _ in $(seq 1 50); do curl -s -o /dev/null "http://127.0.0.1:$PORT/api/runs" && break; sleep 0.2; done
rm -rf "$OUT" && mkdir -p "$OUT" || exit 1
"$PY" "$ROOT/scripts/export-static.py" "http://127.0.0.1:$PORT" "$OUT/api" || exit 1
cd "$ROOT/apps/orbital-ui" || exit 1
VITE_PUBLISHED=1 VITE_EXPORTED="$(date -u +%Y-%m-%d)" npx vite build --outDir "$OUT/page" --emptyOutDir >/dev/null || exit 1
mv "$OUT/api" "$OUT/page/api" && mv "$OUT/page"/* "$OUT/page"/.[!.]* "$OUT"/ 2>/dev/null; rmdir "$OUT/page" 2>/dev/null
touch "$OUT/.nojekyll" # GitHub Pages serves the files as they are
echo "published copy written to $OUT"
