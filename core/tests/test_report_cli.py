from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest

import simcore
from simcore.charts import format_number
from simcore.cli import main
from simcore.montecarlo import run_monte_carlo
from simcore.scenario import load_scenario
from simcore.store import CSV_FILE, META_FILE, REPORT_FILE, RESULTS_FILE, save_run

from .conftest import ScenarioWriter

FIXED = {"arrival": {"dist": "fixed", "mean_seconds": 600.0}, "service": {"dist": "fixed", "mean_seconds": 450.0}}
REAL = {
    "name": "Call log",
    "kind": "real",
    "origin": "exported from the phone system",
    "fetched_at": "2026-11-01T00:00:00Z",
}


def make(write_scenario: ScenarioWriter, tmp_path: Path, **kwargs: Any) -> tuple[Path, str, dict[str, Any]]:
    directory = save_run(run_monte_carlo(load_scenario(write_scenario(**kwargs))), tmp_path / "runs")
    page = (directory / REPORT_FILE).read_text(encoding="utf-8")
    return directory, page, json.loads((directory / META_FILE).read_text(encoding="utf-8"))


def test_the_report_shows_ranges_assumptions_sources_and_trace(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    changes = {"assumptions": ["Arrivals are random.", "Nobody leaves the line."]}
    directory, page, meta = make(write_scenario, tmp_path, changes=changes)
    for expected in (
        "Test queue",
        "Arrivals are random.",
        "Nobody leaves the line.",
        "SYNTHETIC",
        "made by simcore tests with seed 11",
        "10th to 90th percentile",
        "worst of 5 runs",
        "no better direction",  # utilization has no better direction, so no worst case is claimed
        "Only 5 runs",
        meta["run_id"],
        meta["results_sha256"],
        meta["scenario_sha256"],
        meta["code"]["simcore_sha256"],
        "simcore replay",
    ):
        assert expected in page, expected
    for name in ("mean_wait_seconds", "jobs_completed", "longest_line", "utilization"):
        assert f"<strong>{name}</strong>" in page
    assert page.count("<svg") == 4
    assert str(tmp_path) not in page  # no local paths on a page that may be shared


def test_the_report_loads_nothing_from_outside(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    _, page, _ = make(write_scenario, tmp_path)
    for forbidden in ("http://", "https://", "<script", "<link", "<img", "@import", "url("):
        assert forbidden not in page, forbidden


def test_text_from_the_scenario_is_escaped(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    changes = {"name": "<script>alert(1)</script>", "assumptions": ['He said "5 < 6" & left']}
    _, page, _ = make(write_scenario, tmp_path, changes=changes)
    assert "<script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "He said &quot;5 &lt; 6&quot; &amp; left" in page


def test_real_data_shows_its_age_and_empty_lists_say_so(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    _, page, _ = make(write_scenario, tmp_path, changes={"data_sources": [REAL]})
    assert ">REAL<" in page and "days before this run" in page and "exported from the phone system" in page
    _, page, _ = make(write_scenario, tmp_path, changes={"data_sources": [], "assumptions": []}, name="bare.yaml")
    assert "This run used no outside data." in page
    assert "No assumptions were stated in the scenario file." in page


def test_enough_runs_drop_the_warning_and_equal_runs_say_so(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    _, page, _ = make(write_scenario, tmp_path, changes={"monte_carlo": {"runs": 30}})
    assert "Only 30 runs" not in page and "worst of 30 runs" in page
    _, page, _ = make(write_scenario, tmp_path, replace={"inputs": FIXED}, name="fixed.yaml")
    assert page.count("All 5 runs gave") == 4 and "<svg" not in page


def test_the_csv_matches_the_results(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    vary = {"service.mean_seconds": {"dist": "uniform", "low": 250.0, "high": 350.0}}
    directory, _, _ = make(write_scenario, tmp_path, changes={"monte_carlo": {"vary": vary}})
    results = json.loads((directory / RESULTS_FILE).read_text(encoding="utf-8"))
    rows = list(csv.DictReader(io.StringIO((directory / CSV_FILE).read_text(encoding="utf-8"))))
    assert len(rows) == 5
    assert list(rows[0])[:3] == ["run", "seed", "varied:service.mean_seconds"]
    for row, rep in zip(rows, results["replications"], strict=True):
        assert int(row["run"]) == rep["index"] and row["seed"] == rep["seed"]
        assert float(row["varied:service.mean_seconds"]) == rep["varied"]["service.mean_seconds"]
        assert float(row["mean_wait_seconds"]) == rep["metrics"]["mean_wait_seconds"]  # full precision


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (0, "0"),
        (3.0, "3"),
        (1.5, "1.5"),
        (0.123456, "0.1235"),
        (12345.6, "12,346"),
        (2.5e7, "2.500e+07"),
        (0.0002, "2.000e-04"),
    ],
)
def test_numbers_are_written_plainly(value: float, text: str) -> None:
    assert format_number(value) == text


# Command line ----------------------------------------------------------------


def test_validate_and_run_and_replay(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_scenario()
    assert main(["validate", str(path)]) == 0
    assert "valid (5 runs of reference.single_server_queue)" in capsys.readouterr().out

    assert main(["run", str(path), "--out", str(tmp_path / "runs")]) == 0
    out = capsys.readouterr().out
    assert "mean_wait_seconds (s): median" in out and "10th to 90th percentile" in out and "worst of 5 runs" in out
    assert "only 5 runs" in out and "saved to" in out
    directory = next((tmp_path / "runs").iterdir())

    assert main(["replay", str(directory)]) == 0
    assert "identical" in capsys.readouterr().out

    assert main(["models"]) == 0
    listed = capsys.readouterr().out
    assert "reference.single_server_queue:" in listed and "reference.reorder_point_inventory:" in listed


def test_a_broken_file_gives_a_list_and_exit_code_2(
    write_scenario: ScenarioWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_scenario({"seed": -1, "window": {"days": 0}})
    assert main(["validate", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "scenario.yaml: 2 problems found" in captured.err
    assert "  - seed:" in captured.err and "  - window.days:" in captured.err
    assert "Traceback" not in captured.err

    assert main(["run", str(path.with_name("missing.yaml"))]) == 2
    assert "1 problem found" in capsys.readouterr().err
    assert main(["replay", str(path.parent / "nowhere")]) == 2
    assert capsys.readouterr().err.startswith("error: ")


def test_a_real_process_never_shows_a_stack_trace(write_scenario: ScenarioWriter) -> None:
    path = write_scenario({"monte_carlo": {"runs": 1}, "inputs": {"arrival": {"mean_seconds": "fast"}}})
    done = subprocess.run(
        [sys.executable, "-m", "simcore", "run", str(path)], capture_output=True, text=True, check=False
    )
    assert done.returncode == 2
    assert "Traceback" not in done.stderr and 'File "' not in done.stderr
    assert "monte_carlo.runs" in done.stderr


def test_an_unexpected_error_is_still_not_a_stack_trace(
    write_scenario: ScenarioWriter, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(path: Path) -> None:
        raise RuntimeError("disk on fire")

    monkeypatch.setattr("simcore.cli.load_scenario", boom)
    path = write_scenario()
    assert main(["validate", str(path)]) == 3
    err = capsys.readouterr().err
    assert "internal error: RuntimeError: disk on fire" in err and "--debug" in err and "Traceback" not in err
    with pytest.raises(RuntimeError, match="disk on fire"):
        main(["--debug", "validate", str(path)])


def test_the_version_is_written_once() -> None:
    assert simcore.__version__ == version("simcore")
