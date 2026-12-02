"""Command line: validate a scenario, run it, replay a stored run, compare runs, list models.

Exit codes: 0 done, 1 a replay did not match, 2 a problem the user can fix (shown in
plain words, never a stack trace), 3 an unexpected internal error.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from .charts import format_number
from .compare import compare_html, compare_text, load_runs
from .errors import ScenarioError, SimcoreError, StoreError
from .model import get_model, known_models
from .montecarlo import MonteCarloResult, check_model, run_monte_carlo
from .report import SMALL_STUDY
from .scenario import load_scenario
from .store import REPORT_FILE, prepare_store, replay, save_run


def _print_summary(result: MonteCarloResult) -> None:
    runs = len(result.replications)
    print(f"{result.loaded.scenario.name}: {runs} runs, seed {result.loaded.scenario.seed}")
    for metric in result.loaded.model.metrics:
        s = result.summary[metric.name]
        worst = "no better direction" if s.worst is None else f"worst of {runs} runs {format_number(s.worst)}"
        print(
            f"  {metric.name} ({metric.unit}): median {format_number(s.median)}, "
            f"10th to 90th percentile {format_number(s.p10)} to {format_number(s.p90)}, {worst}"
        )
    if runs < SMALL_STUDY:
        print(f"  note: only {runs} runs, so the percentiles are rough; use {SMALL_STUDY} or more")


def _run(args: argparse.Namespace) -> int:
    if args.command == "models":
        for name in known_models():
            print(f"{name}: {get_model(name).summary}")
        return 0
    if args.command == "validate":
        loaded = load_scenario(args.scenario)
        check_model(loaded)
        print(f"{args.scenario.name}: valid ({loaded.scenario.monte_carlo.runs} runs of {loaded.scenario.model})")
        return 0
    if args.command == "run":
        loaded = load_scenario(args.scenario)
        check_model(loaded)
        prepare_store(args.out)  # find out now, not after the whole study, that the results cannot be saved
        result = run_monte_carlo(loaded)
        directory = save_run(result, args.out)
        _print_summary(result)
        print(f"saved to {directory}")
        print(f"report: {directory / REPORT_FILE}")
        return 0
    if args.command == "compare":
        runs = load_runs(args.run_dirs)
        page = compare_html(runs)
        try:
            args.out.write_text(page, encoding="utf-8")
        except OSError as exc:
            raise StoreError(f"could not write {args.out}: {exc.strerror or exc}") from None
        print(compare_text(runs), end="")
        print(f"comparison page: {args.out}")
        return 0
    outcome = replay(args.run_dir)
    for note in outcome.notes:
        print(f"note: {note}")
    if outcome.identical:
        print(f"identical: the rerun gave the same results (SHA-256 {outcome.replayed_sha256})")
        return 0
    print(f"DIFFERENT: stored results {outcome.stored_sha256}, rerun gave {outcome.replayed_sha256}")
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="simcore", description="Seeded, repeatable simulation runs.")
    parser.add_argument("--debug", action="store_true", help="show the full trace of an unexpected error")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("models", help="list the models a scenario can name")
    validate = commands.add_parser("validate", help="check a scenario file without running it")
    validate.add_argument("scenario", type=Path)
    run = commands.add_parser("run", help="run a scenario and save the run folder")
    run.add_argument("scenario", type=Path)
    run.add_argument("--out", type=Path, default=Path("runs"), help="where run folders are kept (default: runs)")
    again = commands.add_parser("replay", help="rerun a stored run and compare the results")
    again.add_argument("run_dir", type=Path)
    versus = commands.add_parser("compare", help="put two or more stored runs side by side; the first is the baseline")
    versus.add_argument("run_dirs", type=Path, nargs="+", metavar="run_dir")
    versus.add_argument(
        "--out", type=Path, default=Path("compare.html"), help="the page to write (default: compare.html)"
    )
    args = parser.parse_args(argv)

    try:
        return _run(args)
    except KeyboardInterrupt:
        print("stopped before finishing; nothing was saved", file=sys.stderr)
        return 130
    except ScenarioError as exc:
        count = len(exc.problems)
        print(f"{exc.source}: {count} problem{'s' if count != 1 else ''} found", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2
    except SimcoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # the last line of defence: still no stack trace unless asked for
        if args.debug:
            raise
        print(f"internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("Run again with --debug for the full trace.", file=sys.stderr)
        return 3
