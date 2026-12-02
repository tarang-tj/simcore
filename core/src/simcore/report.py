"""Exports: a CSV of every run, and a one-page HTML report.

The HTML page loads nothing from outside: no script, no font, no image link. Charts are
inline SVG drawn here. Every figure on it is a range, and the page prints the
assumptions, the data sources and the hashes needed to trace it back to its inputs.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from .charts import esc, format_number, histogram
from .schema import Scenario
from .tables import tables_html

SMALL_STUDY = 30  # below this the 10th and 90th percentiles rest on very few runs

_STYLE = """
body{font:16px/1.5 Georgia,'Times New Roman',serif;color:#111;background:#fff;max-width:920px;
margin:40px auto;padding:0 24px}
h1{font-size:28px;margin:0 0 4px}
h2{font-size:18px;margin:34px 0 8px;border-bottom:1px solid #111;padding-bottom:4px}
h3{font-size:15px;margin:22px 0 6px}
.sub{color:#444;margin:0 0 18px}.note{margin:0 0 6px}.warn{border-left:3px solid #b00020;padding-left:10px}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{text-align:left;padding:7px 10px 7px 0;vertical-align:top;border-bottom:1px solid #ddd}
th{font-weight:normal;color:#444;border-bottom:1px solid #111}
td.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.desc{color:#555;font-size:13px}.mono{font:12px/1.4 ui-monospace,Menlo,monospace;word-break:break-all}
.tag{font:12px/1 ui-monospace,Menlo,monospace;border:1px solid #111;padding:2px 5px}
svg text{font:10px ui-monospace,Menlo,monospace;fill:#555}.bar{fill:#555}.band{fill:#e6e4dc}
.median{stroke:#b00020;stroke-width:1.5}.axis{stroke:#111;stroke-width:1}.flat{color:#555;font-size:13px;margin:0}
footer{margin:36px 0 20px;color:#555;font-size:13px}
"""


def _csv_cell(value: object) -> object:
    """Text that a spreadsheet would run as a formula gets a leading apostrophe, so it stays text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def replications_csv(results: Mapping[str, Any]) -> str:
    """One row per run, with full-precision numbers."""
    metric_names = [metric["name"] for metric in results["metrics"]]
    varied_names = sorted({name for rep in results["replications"] for name in rep["varied"]})
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["run", "seed", *[f"varied:{name}" for name in varied_names], *metric_names])
    for rep in results["replications"]:
        writer.writerow(
            [
                rep["index"],
                rep["seed"],
                *[_csv_cell(rep["varied"].get(name, "")) for name in varied_names],
                *[repr(rep["metrics"][name]) for name in metric_names],
            ]
        )
    return buffer.getvalue()


def _plural(count: float, word: str) -> str:
    return word if count == 1 else word + "s"


def _results_rows(results: Mapping[str, Any]) -> str:
    runs = results["runs"]
    rows = []
    for metric in results["metrics"]:
        name = metric["name"]
        summary = results["summary"][name]
        values = [rep["metrics"][name] for rep in results["replications"]]
        if summary["worst"] is None:
            worst = f"no better direction; ran {format_number(summary['min'])} to {format_number(summary['max'])}"
        else:
            worst = f"{format_number(summary['worst'])} (worst of {runs} runs)"
        rows.append(
            "<tr>"
            f'<td><strong>{esc(name)}</strong> <span class="desc">({esc(metric["unit"])})</span>'
            f'<div class="desc">{esc(metric["description"])}</div></td>'
            f'<td class="num">{esc(format_number(summary["median"]))}</td>'
            f'<td class="num">{esc(format_number(summary["p10"]))} to {esc(format_number(summary["p90"]))}</td>'
            f"<td>{esc(worst)}</td>"
            f"<td>{histogram(values, summary)}</td>"
            "</tr>"
        )
    return "".join(rows)


def _source_rows(scenario: Scenario, created_at: datetime) -> str:
    rows = []
    for source in scenario.data_sources:
        if source.kind == "real" and source.fetched_at is not None:
            age_days = (created_at - source.fetched_at).total_seconds() / 86400
            when = f"{age_days:.1f} days before this run" if age_days >= 0 else "dated after this run was made"
            detail = f"fetched {source.fetched_at.isoformat()} ({when})"
        else:
            detail = f"made by {source.generator} with seed {source.seed}"
        note = f'<div class="desc">{esc(source.note)}</div>' if source.note else ""
        rows.append(
            f"<tr><td>{esc(source.name)}{note}</td>"
            f'<td><span class="tag">{"REAL" if source.kind == "real" else "SYNTHETIC"}</span></td>'
            f"<td>{esc(source.origin)}</td><td>{esc(detail)}</td></tr>"
        )
    return "".join(rows)


def _table(head: Sequence[str], body: str) -> str:
    return (
        "<table><thead><tr>"
        + "".join(f"<th>{esc(h)}</th>" for h in head)
        + f"</tr></thead><tbody>{body}</tbody></table>"
    )


def render_html(results: Mapping[str, Any], scenario: Scenario, meta: Mapping[str, Any]) -> str:
    runs = results["runs"]
    created_at = datetime.fromisoformat(meta["created_at"])
    code = meta["code"]
    commit = code["git_commit"] or "not committed"
    if code["git_commit"] and code["git_dirty"]:
        commit += " (with uncommitted changes)"

    notes = [
        f'<p class="note">Each figure is a range across {runs} seeded runs of this one scenario. '
        f"&ldquo;Worst&rdquo; is the worst of those {runs} runs, not a guaranteed limit.</p>"
    ]
    if runs < SMALL_STUDY:
        notes.append(
            f'<p class="note warn">Only {runs} runs: the 10th and 90th percentiles rest on very few values. '
            f"Use {SMALL_STUDY} or more for a steadier range.</p>"
        )

    if scenario.assumptions:
        assumptions = "<ol>" + "".join(f"<li>{esc(item)}</li>" for item in scenario.assumptions) + "</ol>"
    else:
        assumptions = "<p>No assumptions were stated in the scenario file.</p>"

    if scenario.data_sources:
        sources = _table(["Source", "Kind", "Where it came from", "When"], _source_rows(scenario, created_at))
    else:
        sources = (
            "<p>The scenario file describes no data source for the input files listed below, "
            "so this report cannot say where they came from.</p>"
            if meta["input_files"]
            else "<p>This run used no outside data. Every value comes from the scenario file.</p>"
        )
    if meta["input_files"]:
        file_rows = "".join(
            f'<tr><td>{esc(item["name"])}</td><td class="num">{item["size_bytes"]:,} bytes</td>'
            f'<td class="mono">{esc(item["sha256"])}</td></tr>'
            for item in meta["input_files"]
        )
        sources += "<h2>Input files</h2>" + _table(["File", "Size", "SHA-256"], file_rows)

    trace = [
        ("Run", meta["run_id"]),
        ("Seed", scenario.seed),
        ("Scenario file SHA-256", results["scenario"]["sha256"]),
        ("Scenario plus input files SHA-256", results["scenario"]["inputs_sha256"]),
        ("Results SHA-256", meta["results_sha256"]),
        ("simcore", f"{code['simcore_version']} (source SHA-256 {code['simcore_sha256']})"),
        ("Model code", f"{code['model_package']} (source SHA-256 {code['model_package_sha256'] or 'not in a file'})"),
        ("Libraries", ", ".join(f"{name} {number}" for name, number in code["dependencies"].items())),
        ("Git commit", commit),
        ("Python and platform", f"{meta['python_version']} on {meta['platform']}"),
        ("Made at", meta["created_at"]),
    ]
    trace_rows = "".join(f'<tr><td>{esc(k)}</td><td class="mono">{esc(v)}</td></tr>' for k, v in trace)
    window = scenario.window

    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(scenario.name)}</title><style>{_STYLE}</style></head><body>"
        f"<h1>{esc(scenario.name)}</h1>"
        f'<p class="sub">Model {esc(scenario.model)} &middot; {runs} runs &middot; '
        f"{esc(window.start.isoformat())} for {esc(format_number(window.days))} {_plural(window.days, 'day')}</p>"
        + "".join(notes)
        + "<h2>Results</h2>"
        + _table(["Measure", "Median", "10th to 90th percentile", "Worst case", "Spread"], _results_rows(results))
        + (tables_html(results["tables"]) if "tables" in results else "")
        + f"<h2>Assumptions</h2>{assumptions}"
        + f"<h2>Data sources</h2>{sources}"
        + "<h2>How to trace this report</h2>"
        + _table(["What", "Value"], trace_rows)
        + '<footer>To check this report, run <span class="mono">simcore replay</span> on its run folder: '
        "it reruns the stored scenario and compares the results hash. This page loads nothing from outside.</footer>"
        "</body></html>\n"
    )
