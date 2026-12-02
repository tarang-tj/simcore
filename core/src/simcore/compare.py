"""Side-by-side comparison of stored runs. The first run is the baseline the others are read against.

Nothing is rerun and nothing is recomputed: every figure is read from the run folders, after
checking that no stored file was edited. The page lists what differs between the scenario
files, so a change in a result can be traced to the change in an input.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .charts import esc, format_number, range_bar
from .errors import StoreError
from .report import _STYLE, _table
from .scenario import _UniqueKeyLoader
from .store import RESULTS_FILE, SCENARIO_FILE, read_run

NOT_SET = "not set"


@dataclass(frozen=True)
class RunView:
    label: str
    meta: dict[str, Any]
    results: dict[str, Any]
    scenario: dict[str, Any]  # the stored scenario file, as plain data


def _flatten(value: object, prefix: str, out: dict[str, str]) -> None:
    """Every leaf value under its dotted path, written as JSON so that 1, "1", none and "" stay different."""
    if isinstance(value, dict) and value:
        for key in value:
            _flatten(value[key], f"{prefix}.{key}" if prefix else str(key), out)
    elif isinstance(value, list) and value:
        for index, item in enumerate(value):
            _flatten(item, f"{prefix}[{index}]", out)
    else:
        out[prefix] = json.dumps(value, ensure_ascii=False, default=str)


def differences(base: Mapping[str, Any], other: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """(setting, baseline value, this run's value) for every setting that differs, apart from the name."""
    left: dict[str, str] = {}
    right: dict[str, str] = {}
    _flatten({key: value for key, value in base.items() if key != "name"}, "", left)
    _flatten({key: value for key, value in other.items() if key != "name"}, "", right)
    return [
        (path, left.get(path, NOT_SET), right.get(path, NOT_SET))
        for path in sorted(set(left) | set(right))
        if left.get(path) != right.get(path)
    ]


def load_runs(directories: Sequence[Path]) -> list[RunView]:
    if len(directories) < 2:
        raise StoreError("a comparison needs at least two run folders; the first is the baseline")
    if len({directory.resolve() for directory in directories}) != len(directories):
        raise StoreError("the same run folder was given twice; a run cannot be compared with itself")
    loaded: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    for directory in directories:
        meta, stored = read_run(directory)
        try:
            results = json.loads(stored[RESULTS_FILE])
            scenario = yaml.load(stored[SCENARIO_FILE].decode("utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506
            usable = (
                isinstance(results["metrics"], list)
                and isinstance(results["summary"], dict)
                and isinstance(meta["run_id"], str)
                and all(key in results["scenario"] for key in ("name", "model", "seed", "window", "sha256"))
                and isinstance(results["runs"], int)
            )
        except (ValueError, KeyError, TypeError, yaml.YAMLError, RecursionError):
            usable = False
        if not usable or not isinstance(scenario, dict):
            raise StoreError(f"the stored files in {directory} could not be read as a run")
        loaded.append((meta, results, scenario))

    first = loaded[0][1]
    for directory, (_, results, _) in zip(directories[1:], loaded[1:], strict=True):
        if results["scenario"]["model"] != first["scenario"]["model"] or results["metrics"] != first["metrics"]:
            raise StoreError(
                f"{directory} cannot be compared with {directories[0]}: the runs do not report the same measures "
                f"(models {results['scenario']['model']} and {first['scenario']['model']}; a different model, "
                "or a different version of one), so there is nothing to put side by side"
            )
    names = [results["scenario"]["name"] for _, results, _ in loaded]
    return [
        RunView(name if names.count(name) == 1 else f"{name} [{meta['run_id']}]", meta, results, scenario)
        for name, (meta, results, scenario) in zip(names, loaded, strict=True)
    ]


def reading(better: str, baseline: Mapping[str, Any], summary: Mapping[str, Any]) -> str:
    """One plain phrase for how a run's median sits against the baseline's."""
    change = summary["median"] - baseline["median"]
    if change == 0:
        return "same as the baseline"
    word = "changed" if better == "neutral" else ("better" if (change > 0) == (better == "higher") else "worse")
    inside = baseline["p10"] <= summary["median"] <= baseline["p90"]
    return f"{word}, but inside the baseline's own 10th to 90th range" if inside else word


def _change(baseline: float, value: float) -> str:
    change = value - baseline
    if change == 0:
        return "0"
    sign = "+" if change > 0 else "-"
    share = abs(change) / abs(baseline) * 100 if baseline != 0 else math.inf
    percent = f" ({sign}{share:.1f}%)" if share < 1e6 else ""  # a baseline of zero, or next to it, has no percent
    return f"{sign}{format_number(abs(change))}{percent}"


def cautions(runs: Sequence[RunView]) -> list[str]:
    """Things that make a difference between the runs harder to read."""
    base = runs[0]
    notes: list[str] = []
    for run in runs[1:]:
        if run.results["scenario"]["seed"] != base.results["scenario"]["seed"]:
            notes.append(f"{run.label} uses a different seed from the baseline, so part of any difference is chance.")
        if run.results["runs"] != base.results["runs"]:
            notes.append(f"{run.label} has {run.results['runs']} runs and the baseline has {base.results['runs']}.")
        if run.results["scenario"]["window"] != base.results["scenario"]["window"]:
            notes.append(f"{run.label} covers a different time window from the baseline.")
        files = {item["name"]: item["sha256"] for item in run.meta["input_files"]}
        base_files = {item["name"]: item["sha256"] for item in base.meta["input_files"]}
        for name in sorted(set(files) | set(base_files)):
            if files.get(name) != base_files.get(name):
                notes.append(f"{run.label} read a different input file '{name}' from the baseline's.")
        for key, what in (("simcore_sha256", "simcore"), ("model_package_sha256", "model")):
            if run.meta["code"][key] != base.meta["code"][key]:
                notes.append(f"{run.label} was made with different {what} code from the baseline.")
    return notes


def compare_text(runs: Sequence[RunView]) -> str:
    """The comparison for a terminal: one block per measure."""
    lines = [f"baseline: {runs[0].label}"]
    lines += [f"caution: {note}" for note in cautions(runs)]
    for metric in runs[0].results["metrics"]:
        name = metric["name"]
        base = runs[0].results["summary"][name]
        lines.append(f"{name} ({metric['unit']})")
        for run in runs:
            s = run.results["summary"][name]
            tail = (
                ""
                if run is runs[0]
                else f", {_change(base['median'], s['median'])}, {reading(metric['better'], base, s)}"
            )
            lines.append(
                f"  {run.label}: median {format_number(s['median'])}, "
                f"10th to 90th {format_number(s['p10'])} to {format_number(s['p90'])}{tail}"
            )
    return "\n".join(lines) + "\n"


def _metric_section(metric: Mapping[str, Any], runs: Sequence[RunView]) -> str:
    name = metric["name"]
    summaries = [run.results["summary"][name] for run in runs]
    base = summaries[0]
    low = min(s["p10"] for s in summaries)
    high = max(s["p90"] for s in summaries)
    rows = []
    for run, s in zip(runs, summaries, strict=True):
        worst = "none" if s["worst"] is None else format_number(s["worst"])
        change = "baseline" if run is runs[0] else _change(base["median"], s["median"])
        note = "" if run is runs[0] else reading(metric["better"], base, s)
        rows.append(
            f"<tr><td>{esc(run.label)}</td>"
            f'<td class="num">{esc(format_number(s["median"]))}</td>'
            f'<td class="num">{esc(format_number(s["p10"]))} to {esc(format_number(s["p90"]))}</td>'
            f'<td class="num">{esc(worst)}</td>'
            f'<td class="num">{esc(change)}</td><td>{esc(note)}</td>'
            f"<td>{range_bar(low, high, s['p10'], s['p90'], s['median'])}</td></tr>"
        )
    direction = {"higher": "higher is better", "lower": "lower is better", "neutral": "no better direction"}
    return (
        f'<h3>{esc(name)} <span class="desc">({esc(metric["unit"])}, {direction[metric["better"]]})</span></h3>'
        f'<p class="desc">{esc(metric["description"])}</p>'
        + _table(
            ["Run", "Median", "10th to 90th percentile", "Worst run", "Median against baseline", "Reading", "Range"],
            "".join(rows),
        )
    )


def compare_html(runs: Sequence[RunView]) -> str:
    base = runs[0]
    title = f"{base.label} against {len(runs) - 1} other {'run' if len(runs) == 2 else 'runs'}"
    notes = [
        f'<p class="note">The baseline is &ldquo;{esc(base.label)}&rdquo;. Every figure is a range across the seeded '
        "runs of one stored scenario; nothing on this page was rerun or recomputed.</p>"
    ] + [f'<p class="note warn">{esc(note)}</p>' for note in cautions(runs)]

    changed = []
    for run in runs[1:]:
        diff = differences(base.scenario, run.scenario)
        rows = "".join(
            f'<tr><td class="mono">{esc(path)}</td><td>{esc(a)}</td><td>{esc(b)}</td></tr>' for path, a, b in diff
        )
        body = (
            _table(["Setting", "Baseline", "This run"], rows)
            if diff
            else "<p>The scenario files are the same apart from the name. See the cautions above for input files.</p>"
        )
        changed.append(f"<h3>{esc(run.label)}</h3>{body}")

    trace_rows = "".join(
        f"<tr><td>{esc(run.label)}</td>"
        f'<td class="mono">{esc(run.meta["run_id"])}</td>'
        f'<td class="num">{esc(run.results["scenario"]["seed"])}</td><td class="num">{esc(run.results["runs"])}</td>'
        f'<td class="mono">{esc(run.results["scenario"]["sha256"])}</td>'
        f'<td class="mono">{esc(run.meta["results_sha256"])}</td></tr>'
        for run in runs
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(title)}</title><style>{_STYLE}</style></head><body>"
        f"<h1>{esc(title)}</h1>"
        f'<p class="sub">Model {esc(base.results["scenario"]["model"])}</p>'
        + "".join(notes)
        + "<h2>Results side by side</h2>"
        + "".join(_metric_section(metric, runs) for metric in base.results["metrics"])
        + "<h2>What differs from the baseline</h2>"
        + "".join(changed)
        + "<h2>How to trace this page</h2>"
        + _table(["Run", "Run folder", "Seed", "Runs", "Scenario file SHA-256", "Results SHA-256"], trace_rows)
        + '<footer>Each row above is a stored run. Run <span class="mono">simcore replay</span> on a run folder '
        "to rerun it and check its results hash. This page loads nothing from outside.</footer>"
        "</body></html>\n"
    )
