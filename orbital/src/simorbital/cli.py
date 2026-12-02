"""Command line for the orbital helpers: fetch a TLE file, and draw a stored run.

    simorbital fetch-tle <https URL> --out elements.tle
    simorbital view <run folder> [<second run folder>] [--out view.html] [--open]

Running a study is done by the core:  simcore run <scenario.yaml>
Exit codes: 0 done, 2 a problem the user can fix.
"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from simcore.errors import SimcoreError

from .fetch import fetch_tle
from .view import write_view


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="simorbital", description="Helpers for the orbital models.")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("fetch-tle", help="download a TLE file and record where and when it came from")
    fetch.add_argument("url")
    fetch.add_argument("--out", type=Path, required=True)
    view = commands.add_parser(
        "view", help="draw a stored coverage run (map, globe, timeline); two runs go side by side"
    )
    view.add_argument("run_dirs", type=Path, nargs="+", metavar="run_dir")
    view.add_argument("--out", type=Path, default=Path("view.html"), help="the page to write (default: view.html)")
    view.add_argument("--open", action="store_true", help="open the page in the default browser")
    args = parser.parse_args(argv)
    try:
        if args.command == "view":
            page = write_view(args.run_dirs, args.out)
            print(f"viewer page: {page}")
            if args.open:
                webbrowser.open(page.resolve().as_uri())
            return 0
        record = fetch_tle(args.url, args.out)
    except SimcoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"saved {record['objects']} objects to {args.out}")
    print(f"element dates {record['oldest_element_date']} to {record['newest_element_date']}")
    print(f"source record: {args.out}.source.yaml (paste its data_sources entry into your scenario)")
    return 0
