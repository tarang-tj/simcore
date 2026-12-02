"""Detail tables, the model's own pre-run check, and the side-by-side comparison of stored runs."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

import pytest
from pydantic import BaseModel, ConfigDict

from simcore.charts import range_bar
from simcore.cli import main
from simcore.compare import _change, cautions, compare_html, compare_text, differences, load_runs, reading
from simcore.engine import Simulation
from simcore.errors import ModelError, StoreError
from simcore.model import MetricSpec, Model, register
from simcore.montecarlo import replication_seed, results_dict, run_monte_carlo
from simcore.scenario import load_scenario
from simcore.store import REPORT_FILE, RESULTS_FILE, save_run
from simcore.tables import MAX_ROWS, MAX_TABLES

from .conftest import ScenarioWriter


class _Loose(BaseModel):
    model_config = ConfigDict(extra="allow")


@register
class _Detail(Model[_Loose]):
    name = "test.detail"
    summary = "Returns the x and cost it is given, adds the tables it is told to, and can refuse in check."
    inputs_model = _Loose
    metrics = (
        MetricSpec(name="x", unit="units", better="higher", description="Given value plus noise"),
        MetricSpec(name="cost", unit="dollars", better="lower", description="Given cost"),
        MetricSpec(name="mood", unit="", better="neutral", description="No better direction"),
    )
    kept: ClassVar[list[bool]] = []

    def check(self, start: datetime, duration_seconds: float, inputs: _Loose, files: Mapping[str, Path]) -> None:
        if (inputs.model_extra or {}).get("refuse"):
            raise ModelError("this study is refused before run 0")

    def run(self, sim: Simulation, inputs: _Loose, files: Mapping[str, Path]) -> Mapping[str, float]:
        given = inputs.model_extra or {}
        type(self).kept.append(sim.keep_tables)
        for table in given.get("tables", []):
            sim.table(table["title"], table["columns"], table["rows"])
        bad = given.get("bad")
        if bad == "wide":
            sim.table("Wide", ["a", "b"], [[1, 2, 3]])
        elif bad == "nan":
            sim.table("Not a number", ["a"], [[float("nan")]])
        elif bad == "bool":
            sim.table("Yes or no", ["a"], [[True]])
        elif bad == "long":
            sim.table("Long", ["a"], [["z" * 201]])
        elif bad == "rows":
            sim.table("Rows", ["a"], [[i] for i in range(int(given["count"]))])
        elif bad == "many":
            for number in range(int(given["count"])):
                sim.table(f"Table {number}", ["a"], [[number]])
        elif bad == "huge":
            sim.table("Huge", ["a"], [[10**5000]])
        elif bad == "surrogate":
            sim.table("Half a character", ["a"], [["\ud800"]])
        elif bad == "generator":
            sim.table("Lazy", ["a"], ([i] for i in range(3)))
        elif bad == "title":
            sim.table("", ["a"], [[1]])
        elif bad == "column name":
            sim.table("Odd head", ["a", 2], [[1, 2]])
        elif bad == "edge":
            sim.table("Edge <i>", ["<u>col"], [["z" * 200]])
            sim.table("Nothing here", ["a"], [])
        elif bad == "no columns":
            sim.table("Empty head", [], [])
        noise = sim.stream("noise").uniform(0.0, float(given.get("spread", 0.0)))
        return {"x": float(given.get("x", 10.0)) + noise, "cost": float(given.get("cost", 5.0)), "mood": 1.0}


def _scenario(write_scenario: ScenarioWriter, inputs: dict[str, Any], name: str = "Detail", **top: Any) -> Path:
    replace = {"model": "test.detail", "inputs": inputs, "name": name, **top}
    return write_scenario(
        replace=replace, name=f"{abs(hash((name, json.dumps(inputs, sort_keys=True), str(top))))}.yaml"
    )


def _saved(
    write_scenario: ScenarioWriter, tmp_path: Path, inputs: dict[str, Any], name: str = "Detail", **top: Any
) -> Path:
    loaded = load_scenario(_scenario(write_scenario, inputs, name, **top))
    return save_run(run_monte_carlo(loaded), tmp_path / "runs")


TABLE = {
    "title": "Passes <b>",
    "columns": ["Who", "Minutes", "Count"],
    "rows": [["P1 & P2", 12.34567, 3], ["P3", 0.5, 1]],
}


# Detail tables ---------------------------------------------------------------


def test_only_the_first_run_keeps_its_tables_and_the_results_say_which(write_scenario: ScenarioWriter) -> None:
    _Detail.kept.clear()
    loaded = load_scenario(_scenario(write_scenario, {"tables": [TABLE]}))
    result = run_monte_carlo(loaded)
    results = results_dict(result)
    assert _Detail.kept == [True, False, False, False, False]
    assert len(result.replications[0].tables) == 1 and all(rep.tables == () for rep in result.replications[1:])
    assert results["tables"] == {
        "run": 0,
        "seed": str(replication_seed(11, 0)),
        "items": [{"title": "Passes <b>", "columns": ["Who", "Minutes", "Count"], "rows": TABLE["rows"]}],
    }
    assert type(results["tables"]["items"][0]["rows"][0][2]) is int  # a whole number stays one


def test_a_model_without_tables_adds_nothing_to_the_results(write_scenario: ScenarioWriter) -> None:
    results = results_dict(run_monte_carlo(load_scenario(_scenario(write_scenario, {}))))
    assert "tables" not in results


def test_the_report_prints_the_tables_escaped_and_says_they_are_one_run(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    page = (_saved(write_scenario, tmp_path, {"tables": [TABLE]}) / REPORT_FILE).read_text(encoding="utf-8")
    assert "<h2>Details from run 0</h2>" in page
    assert f"seed {replication_seed(11, 0)}" in page
    assert "<h3>Passes &lt;b&gt;</h3>" in page
    assert "<th>Who</th><th>Minutes</th><th>Count</th>" in page
    assert '<td>P1 &amp; P2</td><td class="num">12.35</td><td class="num">3</td>' in page
    plain = (_saved(write_scenario, tmp_path, {}) / REPORT_FILE).read_text(encoding="utf-8")
    assert "Details from run" not in plain


@pytest.mark.parametrize(
    ("bad", "says"),
    [
        ("wide", "row 1 must have 2 values"),
        ("nan", "row 1 must have 1 values"),
        ("bool", "row 1 must have 1 values"),
        ("long", "row 1 must have 1 values"),
        ("no columns", "it needs 1 to 12 named columns"),
        ("huge", "row 1 must have 1 values"),
        ("surrogate", "row 1 must have 1 values"),
        ("generator", "the rows must be a list of lists"),
        ("title", "the title must be a short text"),
        ("column name", "every column name must be a short text"),
    ],
)
def test_a_malformed_table_stops_the_study_and_names_the_table(
    write_scenario: ScenarioWriter, bad: str, says: str
) -> None:
    with pytest.raises(ModelError, match=says) as caught:
        run_monte_carlo(load_scenario(_scenario(write_scenario, {"bad": bad})))
    assert "model 'test.detail', detail table" in str(caught.value)


def test_the_row_and_table_limits_are_exact(write_scenario: ScenarioWriter) -> None:
    full = results_dict(run_monte_carlo(load_scenario(_scenario(write_scenario, {"bad": "rows", "count": MAX_ROWS}))))
    assert len(full["tables"]["items"][0]["rows"]) == MAX_ROWS
    with pytest.raises(ModelError, match=f"at most {MAX_ROWS} rows"):
        run_monte_carlo(load_scenario(_scenario(write_scenario, {"bad": "rows", "count": MAX_ROWS + 1})))
    most = results_dict(run_monte_carlo(load_scenario(_scenario(write_scenario, {"bad": "many", "count": MAX_TABLES}))))
    assert len(most["tables"]["items"]) == MAX_TABLES
    with pytest.raises(ModelError, match=f"added {MAX_TABLES + 1} detail tables; the limit is {MAX_TABLES}"):
        run_monte_carlo(load_scenario(_scenario(write_scenario, {"bad": "many", "count": MAX_TABLES + 1})))


def test_a_run_with_tables_replays_identically(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _saved(write_scenario, tmp_path, {"tables": [TABLE], "spread": 2.0})
    assert main(["replay", str(folder)]) == 0
    assert "identical" in capsys.readouterr().out


# The model's own check --------------------------------------------------------


def test_what_a_model_refuses_shows_at_validate_and_before_anything_is_saved(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    refused = _scenario(write_scenario, {"refuse": True})
    assert main(["validate", str(refused)]) == 2
    assert "error: this study is refused before run 0" in capsys.readouterr().err
    _Detail.kept.clear()
    out = tmp_path / "never"
    assert main(["run", str(refused), "--out", str(out)]) == 2
    assert "this study is refused before run 0" in capsys.readouterr().err
    assert not out.exists() and _Detail.kept == []  # no run was made and no folder was created
    assert main(["validate", str(_scenario(write_scenario, {}))]) == 0


# Comparison -------------------------------------------------------------------


def test_reading_follows_the_better_direction_and_flags_a_change_inside_the_range() -> None:
    base = {"median": 10.0, "p10": 9.0, "p90": 11.0}
    assert reading("higher", base, {"median": 12.0}) == "better"
    assert reading("higher", base, {"median": 8.0}) == "worse"
    assert reading("lower", base, {"median": 12.0}) == "worse"
    assert reading("lower", base, {"median": 8.0}) == "better"
    assert reading("neutral", base, {"median": 12.0}) == "changed"
    assert reading("higher", base, {"median": 10.0}) == "same as the baseline"
    assert reading("higher", base, {"median": 10.5}) == "better, but inside the baseline's own 10th to 90th range"
    assert reading("lower", base, {"median": 11.0}) == "worse, but inside the baseline's own 10th to 90th range"
    assert reading("lower", base, {"median": 11.01}) == "worse"
    assert reading("lower", base, {"median": 8.99}) == "better"


def test_a_change_is_shown_with_its_sign_and_its_share_of_the_baseline() -> None:
    assert _change(10.0, 12.0) == "+2 (+20.0%)"
    assert _change(10.0, 7.5) == "-2.5 (-25.0%)"
    assert _change(-4.0, -5.0) == "-1 (-25.0%)"
    assert _change(0.0, 3.0) == "+3"
    assert _change(5.0, 5.0) == "0"


def test_differences_lists_every_setting_that_changed_and_ignores_the_name() -> None:
    base = {"name": "A", "seed": 1, "inputs": {"x": 10.0, "list": [1, 2], "gone": True}}
    other = {"name": "B", "seed": 1, "inputs": {"x": 12.0, "list": [1, 3, 4], "new": {"deep": None}}}
    assert differences(base, other) == [
        ("inputs.gone", "true", "not set"),
        ("inputs.list[1]", "2", "3"),
        ("inputs.list[2]", "not set", "4"),
        ("inputs.new.deep", "not set", "null"),
        ("inputs.x", "10.0", "12.0"),
    ]
    assert differences(base, {**base, "name": "Renamed"}) == []
    # values that print alike are still told apart
    assert differences({"a": None, "b": "1", "c": True}, {"a": "", "b": 1, "c": "True"}) == [
        ("a", "null", '""'),
        ("b", '"1"', "1"),
        ("c", "true", '"True"'),
    ]


def test_two_stored_runs_are_put_side_by_side_from_their_files(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = _saved(write_scenario, tmp_path, {"x": 10.0, "cost": 5.0}, name="Plain <script>")
    second = _saved(write_scenario, tmp_path, {"x": 12.0, "cost": 7.5}, name="Changed")
    page_path = tmp_path / "side.html"
    assert main(["compare", str(first), str(second), "--out", str(page_path)]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("baseline: Plain <script>\n")
    assert "x (units)\n  Plain <script>: median 10, 10th to 90th 10 to 10\n" in printed
    assert "  Changed: median 12, 10th to 90th 12 to 12, +2 (+20.0%), better\n" in printed
    assert "  Changed: median 7.5, 10th to 90th 7.5 to 7.5, +2.5 (+50.0%), worse\n" in printed
    assert "  Changed: median 1, 10th to 90th 1 to 1, 0, same as the baseline\n" in printed
    assert f"comparison page: {page_path}" in printed

    page = page_path.read_text(encoding="utf-8")
    assert "<script>" not in page and "Plain &lt;script&gt;" in page
    for folder in (first, second):
        results_hash = json.loads((folder / "run.json").read_text(encoding="utf-8"))["results_sha256"]
        assert results_hash in page and folder.name in page
    assert '<td class="mono">inputs.x</td><td>10.0</td><td>12.0</td>' in page
    assert '<td class="mono">inputs.cost</td><td>5.0</td><td>7.5</td>' in page
    assert '<td class="num">+2 (+20.0%)</td><td>better</td>' in page
    assert '<td class="num">+2.5 (+50.0%)</td><td>worse</td>' in page
    assert "higher is better" in page and "lower is better" in page and "no better direction" in page
    assert "http" not in page  # the page loads nothing from outside


def test_the_comparison_reads_the_stored_numbers_not_new_ones(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    first = _saved(write_scenario, tmp_path, {"x": 10.0, "spread": 4.0})
    second = _saved(write_scenario, tmp_path, {"x": 11.0, "spread": 4.0})
    runs = load_runs([first, second])
    for run, folder in zip(runs, (first, second), strict=True):
        stored = json.loads((folder / RESULTS_FILE).read_text(encoding="utf-8"))
        assert run.results == stored
    base, other = (run.results["summary"]["x"] for run in runs)
    assert other["median"] - base["median"] == pytest.approx(1.0)  # the same seed gives both runs the same noise
    assert "better, but inside the baseline's own 10th to 90th range" in compare_text(runs)
    assert runs[0].label != runs[1].label and first.name in runs[0].label  # same name, so the folder tells them apart


def test_cautions_name_what_makes_two_runs_hard_to_compare(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    base = _saved(write_scenario, tmp_path, {}, name="Base")
    assert cautions(load_runs([base, _saved(write_scenario, tmp_path, {"x": 11.0}, name="Same terms")])) == []
    seed = _saved(write_scenario, tmp_path, {}, name="Other seed", seed=12)
    count = _saved(write_scenario, tmp_path, {}, name="More runs", monte_carlo={"runs": 6})
    window = _saved(write_scenario, tmp_path, {}, name="Longer", window={"start": "2027-01-01T00:00:00Z", "days": 2})
    notes = cautions(load_runs([base, seed, count, window]))
    assert notes == [
        "Other seed uses a different seed from the baseline, so part of any difference is chance.",
        "More runs has 6 runs and the baseline has 5.",
        "Longer covers a different time window from the baseline.",
    ]
    page = compare_html(load_runs([base, seed]))
    assert '<p class="note warn">Other seed uses a different seed' in page


def test_runs_that_cannot_be_compared_are_refused_plainly(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    detail = _saved(write_scenario, tmp_path, {})
    queue = save_run(run_monte_carlo(load_scenario(write_scenario(name="queue.yaml"))), tmp_path / "runs")
    with pytest.raises(StoreError, match="at least two run folders"):
        load_runs([detail])
    with pytest.raises(StoreError, match="the runs do not report the same measures"):
        load_runs([detail, queue])
    assert main(["compare", str(detail), str(queue), "--out", str(tmp_path / "no.html")]) == 2
    assert "do not report the same measures" in capsys.readouterr().err and not (tmp_path / "no.html").exists()

    edited = _saved(write_scenario, tmp_path, {"x": 3.0})
    results = edited / RESULTS_FILE
    results.write_text(results.read_text(encoding="utf-8").replace("3.0", "9.0"), encoding="utf-8")
    with pytest.raises(StoreError, match="results.json was changed after the run"):
        load_runs([detail, edited])
    assert main(["compare", str(detail), str(tmp_path / "missing")]) == 2


def test_the_range_bar_puts_the_band_and_the_median_where_the_numbers_say() -> None:
    assert range_bar(5.0, 5.0, 5.0, 5.0, 5.0) == ""
    bar = range_bar(0.0, 10.0, 2.0, 8.0, 5.0)
    assert '<rect class="band" x="46.4" y="3" width="127.2"' in bar
    assert '<line class="median" x1="110.0" x2="110.0"' in bar


def test_a_cell_of_exactly_the_limit_an_empty_table_and_markup_in_a_heading_are_handled(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    folder = _saved(write_scenario, tmp_path, {"bad": "edge"})
    stored = json.loads((folder / RESULTS_FILE).read_text(encoding="utf-8"))["tables"]["items"]
    assert stored[0]["rows"] == [["z" * 200]] and stored[1]["rows"] == []
    page = (folder / REPORT_FILE).read_text(encoding="utf-8")
    assert "<h3>Edge &lt;i&gt;</h3>" in page and "<th>&lt;u&gt;col</th>" in page and "<u>" not in page
    assert (
        "<h3>Nothing here</h3><table><thead><tr><th>a</th></tr></thead><tbody></tbody></table>"
        '<p class="flat">No rows.</p>' in page
    )
    assert page.count("No rows.") == 1


def test_every_figure_on_the_comparison_is_the_stored_one_in_its_own_column(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    first = _saved(write_scenario, tmp_path, {"x": 10.0, "spread": 4.0}, name="Wide")
    second = _saved(
        write_scenario, tmp_path, {"x": 13.0, "spread": 9.0}, name="Wider <i>", **{"assumptions": ["<b>bold</b>"]}
    )
    runs = load_runs([first, second])
    text, page = compare_text(runs), compare_html(runs)
    from simcore.charts import format_number as fmt

    for run in runs:
        s = run.results["summary"]["x"]
        assert len({s["median"], s["mean"], s["p10"], s["p90"], s["worst"]}) == 5  # so a swapped column shows
        assert f"{run.label}: median {fmt(s['median'])}, 10th to 90th {fmt(s['p10'])} to {fmt(s['p90'])}" in text
        assert (
            f'<td class="num">{fmt(s["median"])}</td><td class="num">{fmt(s["p10"])} to {fmt(s["p90"])}</td>'
            f'<td class="num">{fmt(s["worst"])}</td>'
        ) in page
        assert (
            f'<td class="num">{run.results["scenario"]["seed"]}</td><td class="num">{run.results["runs"]}</td>' in page
        )
        assert (
            f'<td class="mono">{run.results["scenario"]["sha256"]}</td>'
            f'<td class="mono">{run.meta["results_sha256"]}</td>' in page
        )
    base, other = (run.results["summary"]["x"] for run in runs)
    change = _change(base["median"], other["median"])
    assert f", {change}, " in text and f'<td class="num">{change}</td>' in page
    # both bars share one axis: the wider run's band starts left of the baseline's and ends right of it
    low, high = min(base["p10"], other["p10"]), max(base["p90"], other["p90"])
    for s in (base, other):
        assert range_bar(low, high, s["p10"], s["p90"], s["median"]) in page
    # markup in the second run's name, in a changed setting and in a metric description never reaches the page raw
    assert "<i>" not in page and "<b>" not in page and "Wider &lt;i&gt;" in page
    assert page.count("Wider &lt;i&gt;") >= 4  # metric rows, the differences heading and the trace table
    assert "&lt;b&gt;bold&lt;/b&gt;" in page


def test_cautions_cover_changed_code_and_changed_input_files(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    base = _saved(write_scenario, tmp_path, {}, name="Base")
    other = _saved(write_scenario, tmp_path, {"x": 11.0}, name="Other")
    meta_path = other / "run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["code"]["simcore_sha256"] = "0" * 64
    meta["code"]["model_package_sha256"] = "1" * 64
    meta["input_files"] = [{"name": "elements", "path": "x", "sha256": "2" * 64, "size_bytes": 1}]
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    assert cautions(load_runs([base, other])) == [
        "Other read a different input file 'elements' from the baseline's.",
        "Other was made with different simcore code from the baseline.",
        "Other was made with different model code from the baseline.",
    ]


def test_a_folder_given_twice_a_damaged_record_and_an_unwritable_page_are_plain_errors(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = _saved(write_scenario, tmp_path, {})
    second = _saved(write_scenario, tmp_path, {"x": 11.0})
    with pytest.raises(StoreError, match="the same run folder was given twice"):
        load_runs([first, first])
    assert main(["compare", str(first), str(second), "--out", str(tmp_path / "no" / "such" / "page.html")]) == 2
    assert "could not write" in capsys.readouterr().err
    meta_path = second / "run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    del meta["run_id"]
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    assert main(["compare", str(first), str(second), "--out", str(tmp_path / "page.html")]) == 2
    assert "could not be read as a run" in capsys.readouterr().err
    assert _change(1e-12, 5.0) == "+5"  # no percent of a baseline next to zero
