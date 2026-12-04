"""Save a running local API's answers to files, for a published copy of the orbital page.

    .venv/bin/python scripts/export-static.py http://127.0.0.1:<port> <out folder>

Writes runs.json, views/<run>.json, reports/<run>.html and compare/<a>--<b>.html for every ordered pair of runs. A run the API
refuses to draw (its stored numbers no longer reproduce) is left out of runs.json, so the copy never lists a
run it cannot show. A comparison the API refuses is saved as a page that says why, in the API's words.
"""

from __future__ import annotations

import html
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def fetch(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(
            url, timeout=600
        ) as answer:  # a local address given by the caller
            return answer.status, answer.read()
    except urllib.error.HTTPError as refused:
        return refused.code, refused.read()


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    base, out = sys.argv[1].rstrip("/"), Path(sys.argv[2])
    (out / "views").mkdir(parents=True, exist_ok=True)
    (out / "compare").mkdir(exist_ok=True)
    status, body = fetch(f"{base}/api/runs")
    if status != 200:
        print(f"the API did not list its runs: {status}")
        return 1
    rows = json.loads(body)
    kept = []
    for row in rows:
        status, body = fetch(f"{base}/api/runs/{urllib.parse.quote(row['id'])}/view")
        if status == 200:
            (out / "views" / f"{row['id']}.json").write_bytes(body)
            status, report = fetch(
                f"{base}/api/runs/{urllib.parse.quote(row['id'])}/report"
            )
            if status != 200:
                print(f"the API did not give the report of {row['id']}: {status}")
                return 1
            (out / "reports").mkdir(exist_ok=True)
            (out / "reports" / f"{row['id']}.html").write_bytes(report)
            kept.append(row)
            print(f"saved   {row['id']}", flush=True)
        else:
            print(f"left out {row['id']}: {status} {body[:160]!r}", flush=True)
    (out / "runs.json").write_text(json.dumps(kept), encoding="utf-8")
    for a in kept:
        for b in kept:
            if a["id"] == b["id"]:
                continue
            query = urllib.parse.urlencode([("run", a["id"]), ("run", b["id"])])
            status, body = fetch(f"{base}/api/compare?{query}")
            if status != 200:
                try:
                    why = str(json.loads(body).get("detail", ""))
                except ValueError:
                    why = body.decode("utf-8", "replace")
                body = f"<!doctype html><meta charset='utf-8'><title>Not compared</title><p>These two runs were not compared: {html.escape(why)}</p>".encode()
            (out / "compare" / f"{a['id']}--{b['id']}.html").write_bytes(body)
    print(
        f"{len(kept)} of {len(rows)} runs saved, {len(kept) * (len(kept) - 1)} comparisons"
    )
    return 0 if kept else 1


if __name__ == "__main__":
    sys.exit(main())
