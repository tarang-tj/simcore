"""Does each part actually reach the next? These tests compare outputs with numbers worked out
independently, so a value that is drawn but never used, or computed but printed in the wrong
place, fails here. They were added after a review showed the other tests checked labels only.
"""

from __future__ import annotations

import fractions
import hashlib
import json
import platform
import re
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from simcore.charts import format_number, histogram
from simcore.cli import main
from simcore.engine import Simulation
from simcore.errors import ModelError, ScenarioError, SimulationError, StoreError
from simcore.model import MetricSpec, Model, register
from simcore.montecarlo import replication_seed, results_dict, results_sha256, run_monte_carlo
from simcore.rng import Stream, derive_seed
from simcore.scenario import load_scenario
from simcore.stats import summarize
from simcore.store import CSV_FILE, META_FILE, REPORT_FILE, replay, save_run, source_hash

from .conftest import ScenarioWriter

T0 = datetime(2027, 1, 1, tzinfo=UTC)
EXAMPLE = Path(__file__).parent.parent / "examples" / "help-desk.yaml"
FIXED = {"arrival": {"dist": "fixed", "mean_seconds": 600.0}, "service": {"dist": "fixed", "mean_seconds": 450.0}}


class _Loose(BaseModel):
    model_config = ConfigDict(extra="allow")


def _one(name: str = "x") -> tuple[MetricSpec, ...]:
    return (MetricSpec(name=name, unit="", better="lower", description="A test value"),)


@register
class _ReadsFile(Model[_Loose]):
    name = "test.reads_file"
    summary = "Returns the number written in its input file."
    inputs_model = _Loose
    metrics = _one()

    def run(self, sim: Simulation, inputs: _Loose, files: Mapping[str, Path]) -> Mapping[str, float]:
        return {"x": float(files["value"].read_text(encoding="utf-8"))}


@register
class _EditsItsInputs(Model[_Loose]):
    name = "test.edits_inputs"
    summary = "Pops a value from a list in its inputs, which must not affect the next run."
    inputs_model = _Loose
    metrics = _one()

    def run(self, sim: Simulation, inputs: _Loose, files: Mapping[str, Path]) -> Mapping[str, float]:
        return {"x": float(inputs.model_extra["queue"].pop(0))}  # type: ignore[index]


@register
class _Odd(Model[_Loose]):
    name = "test.odd"
    summary = "Returns what its inputs ask for: a crash, a boolean, or an exact fraction."
    inputs_model = _Loose
    metrics = _one()

    def run(self, sim: Simulation, inputs: _Loose, files: Mapping[str, Path]) -> Mapping[str, float]:
        kind = (inputs.model_extra or {}).get("kind")
        if kind == "crash":
            return {"x": 1 / (sim.now * 0)}
        return {"x": True if kind == "bool" else fractions.Fraction(1, 4)}  # type: ignore[dict-item]


# Inputs reach the model --------------------------------------------------------


def test_a_varied_value_changes_what_the_model_computes(write_scenario: ScenarioWriter) -> None:
    """Jobs every 600 s for a day: 143 arrive (600 ... 85,800) and all are served, so the server is
    busy 143 times the service time. Each run's utilization must follow the value drawn for it."""
    vary = {"service.mean_seconds": {"dist": "choice", "values": [150.0, 300.0]}}
    path = write_scenario(replace={"inputs": FIXED, "monte_carlo": {"runs": 12, "vary": vary}})
    result = run_monte_carlo(load_scenario(path))
    drawn = {rep.varied["service.mean_seconds"] for rep in result.replications}
    assert drawn == {150.0, 300.0}
    for rep in result.replications:
        assert rep.metrics["utilization"] == pytest.approx(143 * rep.varied["service.mean_seconds"] / 86400, rel=1e-12)
        assert rep.metrics["jobs_completed"] == 143


@pytest.mark.parametrize(("days", "jobs"), [(1, 143), (2, 287), (1.1, 157)])
def test_the_window_length_reaches_the_model(write_scenario: ScenarioWriter, days: float, jobs: int) -> None:
    """Arrivals every 600 s, served in 450 s. A job counts only if it finishes inside the window,
    so at 1.1 days the 158th job arrives but is not counted."""
    path = write_scenario({"window": {"days": days}}, replace={"inputs": FIXED})
    result = run_monte_carlo(load_scenario(path))
    assert {rep.metrics["jobs_completed"] for rep in result.replications} == {jobs}


def test_a_fractional_day_window_has_the_right_number_of_steps() -> None:
    """1.1 days is 95,040 s. Floating point makes 1.1 * 86400 a hair more, which used to add a step."""
    from simcore.schema import Window

    window = Window(start=T0, days=1.1)
    assert window.duration_seconds == 95040.0
    sim = Simulation(start=T0, duration_seconds=window.duration_seconds, seed=1)
    assert sum(1 for _ in sim.steps(60.0)) == 1584


def test_an_input_file_reaches_the_model_and_its_hash_is_recorded(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    (tmp_path / "value.txt").write_text("42.5", encoding="utf-8")
    path = write_scenario({"model": "test.reads_file", "input_files": {"value": "value.txt"}}, replace={"inputs": {}})
    loaded = load_scenario(path)
    result = run_monte_carlo(loaded)
    assert {rep.metrics["x"] for rep in result.replications} == {42.5}
    meta = json.loads((save_run(result, tmp_path / "runs") / META_FILE).read_text(encoding="utf-8"))
    assert meta["inputs_sha256"] == loaded.inputs_sha256 != loaded.sha256
    assert meta["input_files"][0]["sha256"] == hashlib.sha256(b"42.5").hexdigest()


def test_an_input_file_changed_during_the_study_is_not_saved_as_traceable(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    value = tmp_path / "value.txt"
    value.write_text("5", encoding="utf-8")
    path = write_scenario({"model": "test.reads_file", "input_files": {"value": "value.txt"}}, replace={"inputs": {}})
    loaded = load_scenario(path)  # hashes the file holding 5
    value.write_text("5000", encoding="utf-8")
    result = run_monte_carlo(loaded)  # the model reads 5000
    with pytest.raises(StoreError, match="changed while the study was running"):
        save_run(result, tmp_path / "runs")


def test_one_run_cannot_change_the_inputs_of_the_next(write_scenario: ScenarioWriter) -> None:
    path = write_scenario({"model": "test.edits_inputs"}, replace={"inputs": {"queue": [10, 20, 30]}})
    result = run_monte_carlo(load_scenario(path))
    assert [rep.metrics["x"] for rep in result.replications] == [10.0] * 5


# Seeds are wired as documented -------------------------------------------------


def test_seed_labels_are_pinned() -> None:
    """Changing a label changes every result and makes every stored run impossible to replay."""
    assert replication_seed(7, 3) == derive_seed(7, "replication", 3) == 229690718035413323607289107932080747412
    sim = Simulation(start=T0, duration_seconds=10, seed=20261202)
    assert sim.stream("arrivals").seed == derive_seed(20261202, "stream", "arrivals")
    assert sim.stream("arrivals").uniform() == 0.7975171635531784
    with pytest.raises(ValueError):
        Stream(-7)


@pytest.mark.skipif(
    (sys.platform, platform.machine()) != ("darwin", "arm64"),
    reason="exponential draws use the platform maths library; this hash was recorded on macOS arm64",
)
def test_the_example_scenario_gives_its_known_results() -> None:
    """One end-to-end number. If it changes, either results changed or old runs no longer replay."""
    results = results_dict(run_monte_carlo(load_scenario(EXAMPLE)))
    assert results_sha256(results) == EXAMPLE_RESULTS_SHA256


EXAMPLE_RESULTS_SHA256 = (
    "8046eb673d9dd0fae54afe476767e524bccb3f14316480fea83d2a8eaff0839c"  # macOS arm64, Python 3.12; see README Limits
)


# The engine --------------------------------------------------------------------


def test_now_follows_each_step() -> None:
    sim = Simulation(start=T0, duration_seconds=3600, seed=1)
    assert [sim.now for _, time in sim.steps(900.0) if sim.now == time] == [0.0, 900.0, 1800.0, 2700.0]


def test_events_and_steps_cannot_be_mixed_in_one_run() -> None:
    stepped = Simulation(start=T0, duration_seconds=10, seed=1)
    next(iter(stepped.steps(1.0)))
    with pytest.raises(SimulationError, match="either events"):
        stepped.at(5.0, lambda: None)
    with pytest.raises(SimulationError, match="already been stepped"):
        stepped.steps(1.0)
    evented = Simulation(start=T0, duration_seconds=10, seed=1)
    evented.at(5.0, lambda: None)
    with pytest.raises(SimulationError, match="either events"):
        evented.steps(1.0)
    evented.run()
    evented.run()  # running again is harmless
    assert evented.now == 10.0


# Model failures ----------------------------------------------------------------


def test_a_model_crash_names_the_run_and_the_seed(write_scenario: ScenarioWriter) -> None:
    path = write_scenario({"model": "test.odd"}, replace={"inputs": {"kind": "crash"}})
    with pytest.raises(ModelError) as caught:
        run_monte_carlo(load_scenario(path))
    message = str(caught.value)
    assert "model 'test.odd' failed in run 0" in message and "ZeroDivisionError" in message
    assert f"seed {replication_seed(11, 0)}" in message


def test_a_boolean_is_not_a_metric_but_an_exact_fraction_is(write_scenario: ScenarioWriter) -> None:
    with pytest.raises(ModelError, match="every metric must be a finite number"):
        run_monte_carlo(load_scenario(write_scenario({"model": "test.odd"}, replace={"inputs": {"kind": "bool"}})))
    path = write_scenario({"model": "test.odd"}, replace={"inputs": {"kind": "fraction"}}, name="fraction.yaml")
    assert {rep.metrics["x"] for rep in run_monte_carlo(load_scenario(path)).replications} == {0.25}


# What is printed is what was computed --------------------------------------------


def saved(write_scenario: ScenarioWriter, tmp_path: Path, **kwargs: Any) -> tuple[Path, dict[str, Any]]:
    result = run_monte_carlo(load_scenario(write_scenario(**kwargs)))
    return save_run(result, tmp_path / "runs", created_at=kwargs.pop("created_at", None)), results_dict(result)


def test_every_cell_of_the_report_matches_the_results(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    directory, results = saved(write_scenario, tmp_path, changes={"monte_carlo": {"runs": 40}})
    page = (directory / REPORT_FILE).read_text(encoding="utf-8")
    for metric in results["metrics"]:
        s = results["summary"][metric["name"]]
        assert s["mean"] != s["median"] and s["max"] != s["p90"]  # so a mix-up between them would show
        row = re.search(rf"<strong>{metric['name']}</strong>.*?</tr>", page, flags=re.S)
        assert row is not None
        cells = re.findall(r'<td class="num">(.*?)</td>', row.group(0))
        assert cells == [format_number(s["median"]), f"{format_number(s['p10'])} to {format_number(s['p90'])}"]
        if s["worst"] is None:
            assert f"ran {format_number(s['min'])} to {format_number(s['max'])}" in row.group(0)
        else:
            assert f"<td>{format_number(s['worst'])} (worst of 40 runs)</td>" in row.group(0)


def test_the_command_line_prints_the_computed_ranges(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_scenario({"monte_carlo": {"runs": 40}})
    results = results_dict(run_monte_carlo(load_scenario(path)))
    assert main(["run", str(path), "--out", str(tmp_path / "runs")]) == 0
    out = capsys.readouterr().out
    s = results["summary"]["mean_wait_seconds"]
    assert s["worst"] == s["max"] != s["p90"]
    expected = (
        f"mean_wait_seconds (s): median {format_number(s['median'])}, 10th to 90th percentile "
        f"{format_number(s['p10'])} to {format_number(s['p90'])}, worst of 40 runs {format_number(s['worst'])}"
    )
    assert expected in out
    jobs = results["summary"]["jobs_completed"]
    assert f"worst of 40 runs {format_number(jobs['min'])}" in out  # more is better, so the worst is the fewest


def test_the_chart_marks_the_median_and_the_10th_to_90th_band() -> None:
    values = [float(v) for v in range(101)]  # 0..100: p10 = 10, median = 50, p90 = 90
    s = summarize(values, "lower")
    svg = histogram(values, {"p10": s.p10, "median": s.median, "p90": s.p90})
    # 250 wide with 4 of padding: x = 4 + value * 2.42
    assert 'class="median" x1="125.0" x2="125.0"' in svg
    assert 'class="band" x="28.2" y="2" width="193.6"' in svg
    assert svg.count('class="bar"') == 10 and ">0<" in svg and ">100<" in svg


@pytest.mark.parametrize(
    ("value", "text"),
    [(-1500.0, "-1,500"), (-0.5, "-0.5"), (-2.5e7, "-2.500e+07"), (-0.0002, "-2.000e-04"), (-3.0, "-3")],
)
def test_negative_numbers_are_written_like_positive_ones(value: float, text: str) -> None:
    assert format_number(value) == text


def test_data_age_is_in_days_and_a_future_date_is_called_out(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    made = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)
    past = {
        "name": "Log",
        "kind": "real",
        "origin": "<b>phone</b> system",
        "fetched_at": (made - timedelta(days=2)).isoformat(),
    }
    future = {**past, "name": "Later", "fetched_at": (made + timedelta(days=30)).isoformat()}
    result = run_monte_carlo(load_scenario(write_scenario({"data_sources": [past, future]})))
    page = (save_run(result, tmp_path / "runs", created_at=made) / REPORT_FILE).read_text(encoding="utf-8")
    assert "(2.0 days before this run)" in page
    assert "(dated after this run was made)" in page
    assert "<b>phone</b>" not in page and "&lt;b&gt;phone&lt;/b&gt; system" in page


def test_input_files_without_a_described_source_are_not_called_no_data(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    (tmp_path / "value.txt").write_text("1", encoding="utf-8")
    changes = {"model": "test.reads_file", "input_files": {"value": "value.txt"}, "data_sources": []}
    directory, _ = saved(write_scenario, tmp_path, changes=changes, replace={"inputs": {}})
    page = (directory / REPORT_FILE).read_text(encoding="utf-8")
    assert "This run used no outside data" not in page
    assert "describes no data source for the input files" in page and "value" in page


def test_text_a_spreadsheet_would_run_is_neutralised_in_the_csv(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    vary = {"label": {"dist": "choice", "values": ["=HYPERLINK(1)", "+1+1", "@SUM(A1)", "plain"]}}
    path = write_scenario(
        {"model": "test.odd"}, replace={"inputs": {"label": "x"}, "monte_carlo": {"runs": 30, "vary": vary}}
    )
    text = (save_run(run_monte_carlo(load_scenario(path)), tmp_path / "runs") / CSV_FILE).read_text(encoding="utf-8")
    cells = {line.split(",")[2] for line in text.splitlines()[1:]}
    assert cells == {"'=HYPERLINK(1)", "'+1+1", "'@SUM(A1)", "plain"}


# The store ---------------------------------------------------------------------


@pytest.mark.parametrize("name", [REPORT_FILE, CSV_FILE])
def test_replay_refuses_an_edited_report_or_csv(write_scenario: ScenarioWriter, tmp_path: Path, name: str) -> None:
    directory, _ = saved(write_scenario, tmp_path)
    target = directory / name
    target.write_text(target.read_text(encoding="utf-8").replace("1", "7", 1), encoding="utf-8")
    with pytest.raises(StoreError, match=f"{re.escape(name)} was changed after the run"):
        replay(directory)


@pytest.mark.parametrize("damage", ["files", "code", "scenario_dir", "input_files"])
def test_replay_explains_a_damaged_run_record(write_scenario: ScenarioWriter, tmp_path: Path, damage: str) -> None:
    directory, _ = saved(write_scenario, tmp_path)
    meta = json.loads((directory / META_FILE).read_text(encoding="utf-8"))
    del meta[damage]
    (directory / META_FILE).write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(StoreError, match="damaged or was written by another version"):
        replay(directory)
    (directory / META_FILE).write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(StoreError, match="damaged"):
        replay(directory)


def test_replay_notes_a_different_python_or_machine(
    write_scenario: ScenarioWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, _ = saved(write_scenario, tmp_path)
    monkeypatch.setattr("simcore.store.platform.python_version", lambda: "3.99.0")
    monkeypatch.setattr("simcore.store.platform.platform", lambda: "another-machine")
    outcome = replay(directory)
    assert outcome.identical
    assert any(note.startswith("Python is 3.99.0 now") for note in outcome.notes)
    assert any(note.startswith("this machine is another-machine") for note in outcome.notes)


def test_replay_notes_changed_code(
    write_scenario: ScenarioWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, _ = saved(write_scenario, tmp_path)
    assert replay(directory).notes == ()
    monkeypatch.setattr("simcore.store.source_hash", lambda name: "0" * 64)
    notes = replay(directory).notes
    assert "the simcore code has changed since the run" in notes
    assert "the model code (simcore) has changed since the run" in notes


def test_a_real_source_needs_a_time_zone_on_its_date(write_scenario: ScenarioWriter) -> None:
    source = {"name": "Log", "kind": "real", "origin": "phone system", "fetched_at": "2027-01-01T08:00:00"}
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_scenario({"data_sources": [source]}))
    assert "needs a time zone" in "\n".join(caught.value.problems)


def test_the_code_hash_reads_file_contents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = tmp_path / "fakepkg"
    package.mkdir()
    (package / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "lonemodule.py").write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    before, alone = source_hash("fakepkg"), source_hash("lonemodule")
    assert before is not None and alone is not None and len(before) == 64
    (package / "__init__.py").write_text("VALUE = 2\n", encoding="utf-8")  # same length, different content
    assert source_hash("fakepkg") != before
    (tmp_path / "neighbour.py").write_text("x = 1\n", encoding="utf-8")
    assert source_hash("lonemodule") == alone  # a plain module is hashed alone, not with its folder
    (tmp_path / "lonemodule.py").write_text("VALUE = 2\n", encoding="utf-8")
    assert source_hash("lonemodule") != alone
    monkeypatch.setitem(sys.modules, "nofile", type(sys)("nofile"))
    assert source_hash("nofile") is None  # code typed into a notebook has no file to hash


def test_a_save_problem_is_found_before_the_study_runs(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x", encoding="utf-8")
    ran: list[int] = []
    monkeypatch.setattr("simcore.cli.run_monte_carlo", lambda loaded: ran.append(1))
    assert main(["run", str(write_scenario()), "--out", str(blocker)]) == 2
    assert capsys.readouterr().err.startswith("error: cannot save runs under")
    assert ran == []  # nothing was simulated


def test_stopping_with_the_keyboard_is_not_a_stack_trace(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(loaded: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("simcore.cli.run_monte_carlo", interrupted)
    assert main(["run", str(write_scenario()), "--out", str(tmp_path / "runs")]) == 130
    assert "stopped before finishing; nothing was saved" in capsys.readouterr().err


# Scenario files that used to crash or be misread ---------------------------------

HEAD = "schema_version: 1\nname: Raw\nmodel: reference.single_server_queue\n"
TAIL = (
    "monte_carlo: {runs: 2}\ninputs:\n  arrival: {dist: fixed, mean_seconds: 10}\n"
    "  service: {dist: fixed, mean_seconds: 5}\nassumptions: []\ndata_sources: []\n"
)


def raw(seed: str = "3", start: str = "2027-03-01T08:00:00Z", extra: str = "") -> str:
    return f"{HEAD}seed: {seed}\nwindow: {{start: {start}, days: 2}}\n{extra}{TAIL}"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (raw(start="2027-02-30T08:00:00Z"), ["line 5", "'2027-02-30T08:00:00Z' cannot be read", "day is out of range"]),
        (raw(start="2027-13-01T08:00:00Z"), ["line 5", "cannot be read"]),
        (raw(seed="010"), ["line 4", "'010' is read as a different number"]),
        (raw(seed="1:30"), ["line 4", "'1:30' is read as a different number"]),
        (raw().replace("schema_version: 1", "schema_version: true"), ["schema_version: must be the whole number 1"]),
        (raw().replace("schema_version: 1", "schema_version: 1.0"), ["schema_version: must be the whole number 1"]),
        (raw(extra="deep: " + "[" * 3000 + "]" * 3000 + "\n"), ["nested too deeply"]),
    ],
    ids=["feb-30", "month-13", "octal", "base-60", "true-as-1", "1.0-as-1", "too-deep"],
)
def test_values_yaml_would_crash_on_or_misread_are_refused_plainly(
    write_text: Callable[[str], Path], text: str, expected: list[str]
) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_text(text))
    for fragment in expected:
        assert fragment in caught.value.problems[0], caught.value.problems
    assert main(["validate", str(write_text(text))]) == 2  # and never the "internal error" exit code


def test_a_number_written_with_an_exponent_is_a_number(write_text: Callable[[str], Path]) -> None:
    loaded = load_scenario(write_text(raw().replace("mean_seconds: 10", "mean_seconds: 1e3")))
    assert loaded.scenario.inputs["arrival"]["mean_seconds"] == 1000.0


VARY_CASES: list[tuple[dict[str, Any], str]] = [
    ({"dist": "uniform", "low": -100.0, "high": 600.0}, "the model does not accept the value -100.0"),
    ({"dist": "choice", "values": [300.0, "fast"]}, "the model does not accept the value 'fast'"),
    ({"dist": "normal", "mean": 300.0, "sd": 10.0, "min": 0.0}, "the model does not accept the value 0.0"),
    ({"dist": "uniform", "low": 1.0, "high": float("inf")}, "finite number"),
    ({"dist": "triangle", "low": 1.0}, "needs dist set to one of 'uniform', 'normal', 'choice'"),
]


@pytest.mark.parametrize(
    ("spec", "expected"), VARY_CASES, ids=["negative-end", "text-choice", "zero-limit", "infinite", "unknown-kind"]
)
def test_varied_values_are_checked_against_the_model_at_load(
    write_scenario: ScenarioWriter, spec: dict[str, Any], expected: str
) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_scenario({"monte_carlo": {"vary": {"service.mean_seconds": spec}}}))
    assert expected in "\n".join(caught.value.problems), caught.value.problems
