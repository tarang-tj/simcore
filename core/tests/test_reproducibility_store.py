"""The acceptance criteria for the core: repeatable runs, and a store that can prove it."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from simcore.errors import StoreError
from simcore.montecarlo import results_bytes, results_dict, run_monte_carlo
from simcore.scenario import load_scenario
from simcore.store import CSV_FILE, META_FILE, REPORT_FILE, RESULTS_FILE, SCENARIO_FILE, replay, save_run

from .conftest import ScenarioWriter

FIXED = {"arrival": {"dist": "fixed", "mean_seconds": 600.0}, "service": {"dist": "fixed", "mean_seconds": 450.0}}


def metrics_of(path: Path) -> list[dict[str, float]]:
    return [rep.metrics for rep in run_monte_carlo(load_scenario(path)).replications]


def test_the_same_seed_gives_identical_results(write_scenario: ScenarioWriter) -> None:
    path = write_scenario({"monte_carlo": {"runs": 8}})
    first = results_bytes(results_dict(run_monte_carlo(load_scenario(path))))
    second = results_bytes(results_dict(run_monte_carlo(load_scenario(path))))
    assert first == second


def test_a_different_seed_changes_only_what_is_random(write_scenario: ScenarioWriter) -> None:
    random_a = metrics_of(write_scenario({"seed": 1}, name="a.yaml"))
    random_b = metrics_of(write_scenario({"seed": 2}, name="b.yaml"))
    assert random_a != random_b
    assert all(a["mean_wait_seconds"] != b["mean_wait_seconds"] for a, b in zip(random_a, random_b, strict=True))

    fixed_a = metrics_of(write_scenario({"seed": 1}, replace={"inputs": FIXED}, name="c.yaml"))
    fixed_b = metrics_of(write_scenario({"seed": 2}, replace={"inputs": FIXED}, name="d.yaml"))
    assert fixed_a == fixed_b  # nothing random in this model, so the seed must not matter
    assert len({json.dumps(rep, sort_keys=True) for rep in fixed_a}) == 1  # and every run is the same


def run_cli(args: list[str], hash_seed: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONHASHSEED": hash_seed}
    return subprocess.run(
        [sys.executable, "-m", "simcore", *args], capture_output=True, text=True, env=env, check=False
    )


def test_separate_processes_give_byte_identical_files(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    """Two fresh Python processes with different hash seeds: nothing may depend on set or dict hashing."""
    vary = {"service.mean_seconds": {"dist": "uniform", "low": 250.0, "high": 350.0}}
    path = write_scenario({"monte_carlo": {"runs": 6, "vary": vary}})
    folders = []
    for hash_seed in ("0", "12345"):
        out = tmp_path / f"runs-{hash_seed}"
        done = run_cli(["run", str(path), "--out", str(out)], hash_seed)
        assert done.returncode == 0, done.stderr
        folders.append(next(out.iterdir()))
    for name in (RESULTS_FILE, CSV_FILE, SCENARIO_FILE):
        assert (folders[0] / name).read_bytes() == (folders[1] / name).read_bytes(), name


def saved(write_scenario: ScenarioWriter, tmp_path: Path, **kwargs: object) -> Path:
    result = run_monte_carlo(load_scenario(write_scenario(**kwargs)))  # type: ignore[arg-type]
    return save_run(result, tmp_path / "runs")


def test_a_run_folder_holds_everything_needed_to_trace_it(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    (tmp_path / "orders.csv").write_text("job\n1\n", encoding="utf-8")
    source = write_scenario({"input_files": {"orders": "orders.csv"}})
    directory = save_run(run_monte_carlo(load_scenario(source)), tmp_path / "runs")
    assert sorted(p.name for p in directory.iterdir()) == sorted(
        [SCENARIO_FILE, RESULTS_FILE, CSV_FILE, REPORT_FILE, META_FILE]
    )
    meta = json.loads((directory / META_FILE).read_text(encoding="utf-8"))
    assert (directory / SCENARIO_FILE).read_bytes() == source.read_bytes()
    assert meta["scenario_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert meta["results_sha256"] == hashlib.sha256((directory / RESULTS_FILE).read_bytes()).hexdigest()
    assert meta["run_id"] == directory.name and meta["results_sha256"][:8] in directory.name
    assert meta["input_files"][0]["sha256"] == hashlib.sha256(b"job\n1\n").hexdigest()
    for key in ("simcore_sha256", "model_package_sha256"):
        assert len(meta["code"][key]) == 64
    assert meta["code"]["model"] == "reference.single_server_queue" and meta["seed"] == 11
    assert meta["python_version"] and meta["platform"]


def test_two_runs_in_the_same_second_do_not_overwrite(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    result = run_monte_carlo(load_scenario(write_scenario()))
    moment = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    first = save_run(result, tmp_path / "runs", created_at=moment)
    second = save_run(result, tmp_path / "runs", created_at=moment)
    assert first != second and second.name == first.name + "-2"
    assert first.name.startswith("20270101T120000Z-test-queue-")


def test_replay_reproduces_a_stored_run(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    outcome = replay(saved(write_scenario, tmp_path))
    assert outcome.identical and outcome.stored_sha256 == outcome.replayed_sha256
    assert outcome.notes == ()


def test_replay_refuses_a_run_that_was_edited(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    directory = saved(write_scenario, tmp_path)
    scenario = directory / SCENARIO_FILE
    original = scenario.read_text(encoding="utf-8")
    scenario.write_text(original.replace("seed: 11", "seed: 12"), encoding="utf-8")
    with pytest.raises(StoreError, match="scenario.yaml was changed after the run"):
        replay(directory)
    scenario.write_text(original, encoding="utf-8")

    results = directory / RESULTS_FILE
    results.write_text(results.read_text(encoding="utf-8").replace('"runs": 5', '"runs": 6'), encoding="utf-8")
    with pytest.raises(StoreError, match="results.json was changed after the run"):
        replay(directory)


def test_replay_needs_a_complete_folder(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    directory = saved(write_scenario, tmp_path)
    (directory / RESULTS_FILE).unlink()
    with pytest.raises(StoreError, match="results.json is missing"):
        replay(directory)
    with pytest.raises(StoreError, match="run.json is missing"):
        replay(tmp_path / "no-such-run")
    (directory / META_FILE).write_text("{not json", encoding="utf-8")
    with pytest.raises(StoreError, match="not valid JSON"):
        replay(directory)


def test_replay_reports_an_input_file_that_changed(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    orders = tmp_path / "orders.csv"
    orders.write_text("job\n1\n", encoding="utf-8")
    directory = saved(write_scenario, tmp_path, changes={"input_files": {"orders": "orders.csv"}})
    orders.write_text("job\n2\n", encoding="utf-8")
    outcome = replay(directory)
    assert outcome.notes == ("input file 'orders' has changed since the run",)
    # the stored scenario and its hash are unchanged, but the combined inputs hash is not, so the results
    # (which carry that hash) are reported as different: a changed input can never pass as the same run
    assert not outcome.identical
