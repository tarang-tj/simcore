"""Start the local API (and the web interface, when it has been bundled).

    simcore-api [--runs runs] [--ui apps/orbital-ui/site] [--port 8750]

It listens on 127.0.0.1 only: nothing on the network can reach it, and it sends nothing out.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from .app import create_app

HOST = "127.0.0.1"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="simcore-api", description="Local API over stored simcore runs.")
    parser.add_argument("--runs", type=Path, default=Path("runs"), help="the folder that holds run folders")
    parser.add_argument("--ui", type=Path, default=Path("apps/orbital-ui/site"), help="the bundled web interface")
    parser.add_argument("--port", type=int, default=8750)
    args = parser.parse_args(argv)
    if not args.runs.is_dir():
        parser.error(f"{args.runs} is not a folder; run a scenario first, or pass --runs")
    ui = args.ui if (args.ui / "index.html").is_file() else None
    print(f"runs: {args.runs.resolve()}")
    print(f"interface: {'http://' + HOST + ':' + str(args.port) + '/' if ui else 'not bundled yet (API only)'}")
    uvicorn.run(create_app(args.runs, ui), host=HOST, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
