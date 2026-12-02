"""Tests added after the second review: hostile scenario files, damaged run records, oversized model
output, and the report fields that nothing was checking. Each one failed, or could not fail, before."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field

from simcore.charts import histogram
from simcore.cli import main
from simcore.engine import Simulation
from simcore.errors import ModelError, ScenarioError, StoreError
from simcore.model import MetricSpec, Model, register
from simcore.montecarlo import draw_overrides, replication_seed, run_monte_carlo
from simcore.rng import Stream, derive_seed
from simcore.scenario import load_scenario
from simcore.store import CSV_FILE, META_FILE, REPORT_FILE, _git_state, prepare_store, replay, save_run, source_hash

from .conftest import ScenarioWriter

HEAD = "schema_version: 1\nname: Raw\nmodel: reference.single_server_queue\n"
BODY = (
    "seed: 3\nwindow: {start: 2027-03-01T08:00:00Z, days: 2}\nmonte_carlo: {runs: 2}\n"
    "inputs:\n  arrival: {dist: fixed, mean_seconds: 10}\n  service: {dist: fixed, mean_seconds: 5}\n"
    "assumptions: []\ndata_sources: []\n"
)
RAW = HEAD + BODY


class _Limits(BaseModel):
    model_config = ConfigDict(extra="allow")
    x: float = Field(default=5.0, ge=0.0, le=10.0)


@register
class _Hostile(Model[_Limits]):
    name = "test.hostile"
    summary = "Returns whatever its inputs ask for, including things a model must never return."
    inputs_model = _Limits
    metrics = (MetricSpec(name="x", unit="", better="lower", description="A test value"),)

    def run(self, sim: Simulation, inputs: _Limits, files: Mapping[str, Path]) -> Mapping[str, float]:
        kind = (inputs.model_extra or {}).get("kind", "x")
        if kind == "refuses":
            raise ModelError("the line never empties")
        returned: Any = {"huge-int": {"x": 10**400}, "huge": {"x": 1e308}, "list": [1.0], "x": {"x": inputs.x}}[kind]
        return returned  # type: ignore[no-any-return]


# Scenario files -------------------------------------------------------------------

BOMB = "a: &a [1,2,3,4,5,6,7,8,9]\n" + "".join(
    f"{name}: &{name} [{','.join(['*' + prev] * 9)}]\n" for prev, name in zip("abcdefghij", "bcdefghijk", strict=True)
)

HOSTILE_FILES = [
    ("alias-bomb", BOMB + RAW, "aliases (*name) are not allowed in a scenario file"),
    ("one-alias", RAW.replace("seed: 3", "base: &s 3\nseed: *s"), "line 5, column 7: aliases (*name) are not allowed"),
    (
        "merge-key",
        RAW.replace("monte_carlo: {runs: 2}", "monte_carlo: {<<: {runs: 2}}"),
        "merge keys (<<) are not allowed",
    ),
    ("bad-bool-tag", RAW.replace("seed: 3", "seed: !!bool maybe"), "line 4, column 7: 'maybe' cannot be read"),
    ("bad-date-tag", RAW.replace("2027-03-01T08:00:00Z", "!!timestamp nope"), "'nope' cannot be read"),
    ("python-tag", RAW.replace("seed: 3", "seed: !!python/object/apply:os.system ['true']"), "not valid YAML"),
    ("hex", RAW.replace("seed: 3", "seed: 0x10"), "'0x10' is read as a different number"),
    ("binary", RAW.replace("seed: 3", "seed: 0b11"), "'0b11' is read as a different number"),
    ("underscores", RAW.replace("seed: 3", "seed: 1_000"), "'1_000' is read as a different number"),
    (
        "base-60-float",
        RAW.replace("mean_seconds: 10", "mean_seconds: 1:30.5"),
        "'1:30.5' is read as a different number",
    ),
    (
        "underscore-float",
        RAW.replace("mean_seconds: 10", "mean_seconds: 1_0.5"),
        "'1_0.5' is read as a different number",
    ),
    ("infinite-input", RAW.replace("mean_seconds: 10", "mean_seconds: .inf"), "inputs.arrival.mean_seconds"),
    ("no-length-window", RAW.replace("days: 2", "days: 1e-300"), "the window must be at least one second long"),
    ("nul-in-file-name", RAW + 'input_files: {d: "a\\0b"}\n', "input_files.d: 'a\\x00b' is not a usable file name"),
    ("long-name", RAW.replace("name: Raw", "name: " + "n" * 121), "name: "),
]


@pytest.mark.parametrize(
    ("text", "expected"), [case[1:] for case in HOSTILE_FILES], ids=[case[0] for case in HOSTILE_FILES]
)
def test_a_hostile_scenario_file_gets_a_plain_refusal_quickly(
    write_text: Callable[[str], Path], capsys: pytest.CaptureFixture[str], text: str, expected: str
) -> None:
    path = write_text(text)
    began = time.monotonic()
    with pytest.raises(ScenarioError) as caught:
        load_scenario(path)
    assert time.monotonic() - began < 2.0  # nested aliases once took minutes and gigabytes
    message = "\n".join(caught.value.problems)
    assert expected in message and len(message) < 2000, message[:500]
    assert main(["validate", str(path)]) == 2  # the user-fixable exit code, never "internal error"
    assert "internal error" not in capsys.readouterr().err


@pytest.mark.parametrize(
    ("written", "value"), [("1e3", 1000.0), ("1.0e3", 1000.0), ("1.5E+2", 150.0), (".5", 0.5), ("7", 7.0)]
)
def test_ordinary_ways_of_writing_a_number_are_read_as_written(
    write_text: Callable[[str], Path], written: str, value: float
) -> None:
    loaded = load_scenario(write_text(RAW.replace("mean_seconds: 10", f"mean_seconds: {written}")))
    assert loaded.scenario.inputs["arrival"]["mean_seconds"] == value


def bounded(write_scenario: ScenarioWriter, vary: dict[str, Any], **inputs: Any) -> Path:
    replace = {"inputs": {"x": 5.0, **inputs}, "monte_carlo": {"runs": 3, "vary": {"x": vary}}}
    return write_scenario({"model": "test.hostile"}, replace=replace)


VARY_TAILS = [
    ({"dist": "normal", "mean": 5.0, "sd": 2.0, "max": 9.0}, "the value -3.0", "add min to keep every draw in range"),
    ({"dist": "normal", "mean": 5.0, "sd": 2.0, "min": 1.0}, "the value 13.0", "add max to keep every draw in range"),
    ({"dist": "normal", "mean": 5.0, "sd": 1.0, "max": 20.0}, "the value 20.0", "inputs.x"),
    ({"dist": "normal", "mean": 5.0, "sd": 1.0, "min": 6.0, "max": 6.0}, "min must be less than max", "vary"),
    ({"dist": "normal", "mean": 5.0, "sd": 1.0, "min": 7.0, "max": 6.0}, "min must be less than max", "vary"),
]


@pytest.mark.parametrize(
    ("vary", "first", "second"), VARY_TAILS, ids=["no-min", "no-max", "max-too-high", "min-is-max", "min-over-max"]
)
def test_a_normal_that_can_leave_the_models_range_is_refused_at_load(
    write_scenario: ScenarioWriter, vary: dict[str, Any], first: str, second: str
) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(bounded(write_scenario, vary))
    message = "\n".join(caught.value.problems)
    assert first in message and second in message, message


def test_a_normal_inside_the_models_range_runs(write_scenario: ScenarioWriter) -> None:
    inside = {"dist": "normal", "mean": 5.0, "sd": 1.0}  # 4 sd out is 1 to 9, inside 0 to 10
    values = [rep.metrics["x"] for rep in run_monte_carlo(load_scenario(bounded(write_scenario, inside))).replications]
    assert len(set(values)) == 3 and all(1.0 < value < 9.0 for value in values)


def test_varying_something_that_is_not_a_number_is_explained_briefly(write_scenario: ScenarioWriter) -> None:
    replace = {
        "inputs": {"x": 5.0, "many": list(range(5000))},
        "monte_carlo": {"runs": 2, "vary": {"many": {"dist": "uniform", "low": 0.0, "high": 1.0}}},
    }
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_scenario({"model": "test.hostile"}, replace=replace))
    assert caught.value.problems == [
        "monte_carlo.vary.many: only a number can be varied with 'uniform' (inputs.many is a list, not a number)"
    ]


# What a model may return ------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("huge-int", "returned 1000000000000000000000000000000000000... for 'x' in run 0"),
        ("huge", "returned 1e+308 for 'x' in run 0; every metric must be a finite number no larger than 1e+300"),
        ("list", "returned list in run 0; it must return a value for each metric by name"),
        ("refuses", "the line never empties"),
    ],
)
def test_impossible_model_output_stops_the_study_in_plain_words(
    write_scenario: ScenarioWriter, capsys: pytest.CaptureFixture[str], tmp_path: Path, kind: str, expected: str
) -> None:
    path = write_scenario({"model": "test.hostile"}, replace={"inputs": {"kind": kind}})
    with pytest.raises(ModelError) as caught:
        run_monte_carlo(load_scenario(path))
    assert expected in str(caught.value)
    if kind == "refuses":  # a model's own refusal says which run it was, so it can be rerun alone
        assert re.fullmatch(rf"run 0 \(seed {replication_seed(11, 0)}\): the line never empties", str(caught.value))
    assert main(["run", str(path), "--out", str(tmp_path / "runs")]) == 2
    assert "internal error" not in capsys.readouterr().err


def test_a_model_cannot_declare_one_metric_twice() -> None:
    twice = (MetricSpec(name="x", unit="", better="lower", description="one"),) * 2
    with pytest.raises(ModelError, match="declares the same metric twice"):
        register(type("Twice", (_Hostile,), {"name": "test.twice", "metrics": twice}))


# Results that must not depend on the machine -------------------------------------------


def test_the_seed_label_for_varied_inputs_is_pinned(write_scenario: ScenarioWriter) -> None:
    vary = {"service.mean_seconds": {"dist": "uniform", "low": 100.0, "high": 200.0}}
    loaded = load_scenario(write_scenario({"monte_carlo": {"vary": vary}}))
    seed = replication_seed(11, 2)
    expected = Stream(derive_seed(seed, "vary"), "vary").uniform(100.0, 200.0)
    assert draw_overrides(loaded, seed) == {"service.mean_seconds": expected}
    assert derive_seed(7, "vary") == VARY_SEED_FOR_7


VARY_SEED_FOR_7 = 227168726484209866785597950775075099020


def test_the_longest_line_matches_a_hand_count(write_scenario: ScenarioWriter) -> None:
    """A job every 600 s, each taking 1,500 s, for 6,000 s. Arrivals at 600 ... 5,400 (nine jobs).
    Job 1 is served 600 to 2,100, job 2 2,100 to 3,600, job 3 3,600 to 5,100, job 4 from 5,100.
    Waiting: 1 at 1,200; 2 at 1,800; 1 at 2,100; 2, 3 at 2,400, 3,000; at 3,600 job 3 starts before the
    arrival is counted (2, then 3); 4 at 4,200; 5 at 4,800; 4 at 5,100; 5 at 5,400. Longest line: 5."""
    fixed = {"arrival": {"dist": "fixed", "mean_seconds": 600.0}, "service": {"dist": "fixed", "mean_seconds": 1500.0}}
    path = write_scenario({"window": {"days": 6000 / 86400}}, replace={"inputs": fixed})
    result = run_monte_carlo(load_scenario(path))
    assert {rep.metrics["longest_line"] for rep in result.replications} == {5.0}
    assert {rep.metrics["jobs_completed"] for rep in result.replications} == {3.0}


# The run store -----------------------------------------------------------------------


def saved_run(write_scenario: ScenarioWriter, tmp_path: Path, **kwargs: Any) -> Path:
    return save_run(run_monte_carlo(load_scenario(write_scenario(**kwargs))), tmp_path / "runs")


def rewrite_meta(directory: Path, change: Callable[[dict[str, Any]], None]) -> None:
    meta = json.loads((directory / META_FILE).read_text(encoding="utf-8"))
    change(meta)
    (directory / META_FILE).write_text(json.dumps(meta), encoding="utf-8")


DAMAGE: list[tuple[str, Callable[[dict[str, Any]], None], str]] = [
    ("no-results-hash", lambda m: m.pop("results_sha256"), "damaged or was written by another version"),
    ("no-code-hash", lambda m: m["code"].pop("simcore_sha256"), "damaged or was written by another version"),
    ("no-model-hash", lambda m: m["code"].pop("model_package_sha256"), "damaged or was written by another version"),
    ("file-name-not-text", lambda m: m.update(input_files=[{"name": [], "sha256": "x"}]), "damaged or was written"),
    ("file-entry-not-fields", lambda m: m.update(input_files=["x"]), "damaged or was written"),
    ("two-results-hashes", lambda m: m.update(results_sha256="0" * 64), "disagrees with itself about the results hash"),
]


@pytest.mark.parametrize(("change", "expected"), [case[1:] for case in DAMAGE], ids=[case[0] for case in DAMAGE])
def test_a_damaged_run_record_is_explained(
    write_scenario: ScenarioWriter, tmp_path: Path, change: Callable[[dict[str, Any]], None], expected: str
) -> None:
    directory = saved_run(write_scenario, tmp_path)
    rewrite_meta(directory, change)
    with pytest.raises(StoreError, match=expected):
        replay(directory)


@pytest.mark.parametrize(
    "text",
    ["[" * 100_000 + "]" * 100_000, '{"runs": ' + "9" * 5000 + "}", "\xff\xfe"],
    ids=["deep", "long-number", "not-text"],
)
def test_an_unreadable_run_record_is_explained(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    directory = saved_run(write_scenario, tmp_path)
    (directory / META_FILE).write_bytes(text.encode("latin-1"))
    with pytest.raises(StoreError, match="is not valid JSON|damaged"):
        replay(directory)
    assert main(["replay", str(directory)]) == 2
    assert "internal error" not in capsys.readouterr().err


def test_many_studies_can_check_the_same_folder_at_once(tmp_path: Path) -> None:
    root = tmp_path / "shared" / "runs"
    errors: list[Exception] = []

    def check() -> None:
        try:
            for _ in range(100):
                prepare_store(root)
        except Exception as exc:  # noqa: BLE001 - the test reports whatever went wrong
            errors.append(exc)

    threads = [threading.Thread(target=check) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == [] and list(root.iterdir()) == []  # no failure, and nothing left behind
    if (
        os.geteuid() == 0
    ):  # root (as inside the container) can write to a read-only folder, so there is nothing to refuse
        return
    root.chmod(0o500)
    try:
        with pytest.raises(StoreError, match="cannot save runs under"):
            prepare_store(root)
    finally:
        root.chmod(0o700)


def test_the_code_hash_notices_a_renamed_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = tmp_path / "renamepkg"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "first.py").write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    before = source_hash("renamepkg")
    (package / "first.py").rename(package / "second.py")
    assert source_hash("renamepkg") != before


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed (the container image has none)")
def test_git_state_tells_a_clean_tree_from_a_changed_one(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        identity = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "-C", str(tmp_path), *identity, *args], check=True, capture_output=True)

    assert _git_state(tmp_path) == (None, None)  # not a repository
    git("init", "-q")
    (tmp_path / "model.py").write_text("x = 1\n", encoding="utf-8")
    git("add", "model.py")
    git("commit", "-q", "-m", "first")
    commit, dirty = _git_state(tmp_path)
    assert commit is not None and re.fullmatch(r"[0-9a-f]{40}", commit) and dirty is False
    (tmp_path / "model.py").write_text("x = 2\n", encoding="utf-8")
    assert _git_state(tmp_path) == (commit, True)


# The report and the CSV ----------------------------------------------------------------


def test_the_trace_on_the_report_shows_the_real_values(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    (tmp_path / "log.txt").write_bytes(b"x" * 1234)
    source = {
        "name": "Made up",
        "kind": "synthetic",
        "generator": "make_log.py",
        "seed": 77,
        "origin": "made for this test",
    }
    changes = {"seed": 12345, "input_files": {"log": "log.txt"}, "data_sources": [source]}
    directory = saved_run(write_scenario, tmp_path, changes=changes)
    meta = json.loads((directory / META_FILE).read_text(encoding="utf-8"))
    results = json.loads((directory / "results.json").read_text(encoding="utf-8"))
    page = (directory / REPORT_FILE).read_text(encoding="utf-8")

    def row(label: str) -> str:
        found = re.search(rf'<tr><td>{re.escape(label)}</td><td class="mono">(.*?)</td></tr>', page)
        assert found is not None, label
        return found.group(1)

    assert row("Seed") == "12345"
    assert results["scenario"]["inputs_sha256"] != results["scenario"]["sha256"]
    assert row("Scenario plus input files SHA-256") == results["scenario"]["inputs_sha256"]
    assert row("Scenario file SHA-256") == results["scenario"]["sha256"]
    assert row("Python and platform") == f"{meta['python_version']} on {meta['platform']}"
    assert meta["input_files"][0]["size_bytes"] == 1234
    assert '<td class="num">1,234 bytes</td>' in page
    assert "made by make_log.py with seed 77" in page


def test_the_report_says_when_the_code_had_uncommitted_changes(
    write_scenario: ScenarioWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = {}
    for dirty in (False, True):
        monkeypatch.setattr("simcore.store._git_state", lambda directory, dirty=dirty: ("a" * 40, dirty))
        directory = saved_run(write_scenario, tmp_path, name=f"dirty-{dirty}.yaml")
        pages[dirty] = (directory / REPORT_FILE).read_text(encoding="utf-8")
    assert "a" * 40 + " (with uncommitted changes)" in pages[True]
    assert "a" * 40 in pages[False] and "uncommitted" not in pages[False]


def test_every_spreadsheet_trigger_is_neutralised(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    values = ["-2+3", "\tcmd", "\rcmd", "=1", "safe"]
    replace = {
        "inputs": {"label": "x"},
        "monte_carlo": {"runs": 40, "vary": {"label": {"dist": "choice", "values": values}}},
    }
    directory = saved_run(write_scenario, tmp_path, changes={"model": "test.hostile"}, replace=replace)
    import csv

    with (directory / CSV_FILE).open(encoding="utf-8", newline="") as handle:
        cells = {line[2] for line in list(csv.reader(handle))[1:]}
    assert cells == {"'-2+3", "'\tcmd", "'\rcmd", "'=1", "safe"}


def test_the_chart_puts_each_run_in_its_own_bar() -> None:
    values = [float(v) for v in range(100)]  # ten bars of ten runs each
    svg = histogram(values, {"p10": 9.9, "median": 49.5, "p90": 89.1})
    heights = re.findall(r'<rect class="bar" x="[\d.]+" y="[\d.]+" width="[\d.]+" height="([\d.]+)"/>', svg)
    assert heights == ["54.0"] * 10
    lopsided = histogram([0.0] * 30 + [10.0] * 10, {"p10": 0.0, "median": 0.0, "p90": 10.0})
    bar = r'<rect class="bar" x="[\d.]+" y="[\d.]+" width="[\d.]+" height="([\d.]+)"/>'
    assert re.findall(bar, lopsided) == ["54.0", "0.0", "0.0", "0.0", "0.0", "18.0"]
