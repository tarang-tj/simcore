from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from simcore.errors import ScenarioError
from simcore.scenario import load_scenario

from .conftest import ScenarioWriter

REAL_SOURCE = {"name": "Orders", "kind": "real", "origin": "a file"}
SYNTHETIC_SOURCE = {"name": "Orders", "kind": "synthetic", "origin": "made up", "generator": "tests"}
VARY_TYPO = {"monte_carlo": {"vary": {"service.mean_secs": {"dist": "uniform", "low": 1, "high": 2}}}}
VARY_TEXT = {"monte_carlo": {"vary": {"arrival.dist": {"dist": "uniform", "low": 1, "high": 2}}}}
VARY_ORDER = {"monte_carlo": {"vary": {"service.mean_seconds": {"dist": "uniform", "low": 5, "high": 5}}}}

BROKEN: list[tuple[str, dict[str, Any], list[str], list[str]]] = [
    ("missing seed", {}, ["seed"], ["seed: is required but missing"]),
    ("negative seed", {"seed": -1}, [], ["seed: must be greater than or equal to 0 (got -1)"]),
    ("seed written as text", {"seed": "11"}, [], ["seed:", "valid integer"]),
    ("zero days", {"window": {"days": 0}}, [], ["window.days:", "greater than 0"]),
    ("yes instead of a number", {"window": {"days": True}}, [], ["window.days:", "valid number"]),
    ("no time zone", {"window": {"start": "2027-01-01T00:00:00"}}, [], ["window.start: needs a time zone"]),
    ("not a date", {"window": {"start": "next tuesday"}}, [], ["window.start: is not a date and time"]),
    ("one run", {"monte_carlo": {"runs": 1}}, [], ["monte_carlo.runs:", "greater than or equal to 2"]),
    ("unknown model", {"model": "no.such"}, [], ["unknown model 'no.such'", "reference.single_server_queue"]),
    ("bad model input", {"inputs": {"arrival": {"mean_seconds": -5}}}, [], ["inputs.arrival.mean_seconds:", "0"]),
    (
        "typo in model input",
        {"inputs": {"arrival": {"mean_secs": 5}}},
        [],
        ["inputs.arrival.mean_secs: is not a known"],
    ),
    ("typo at the top", {"sede": 1}, [], ["sede: is not a known field (check the spelling)"]),
    ("vary a missing input", VARY_TYPO, [], ["there is no 'service.mean_secs' in inputs"]),
    ("vary text as a number", VARY_TEXT, [], ["only a number can be varied with 'uniform'"]),
    ("vary with no width", VARY_ORDER, [], ["low must be less than high"]),
    ("real data, no date", {"data_sources": [REAL_SOURCE]}, [], ["data_sources.0", "needs fetched_at"]),
    ("synthetic, no seed", {"data_sources": [SYNTHETIC_SOURCE]}, [], ["data_sources.0", "needs generator and seed"]),
    ("missing input file", {"input_files": {"log": "nope.csv"}}, [], ["input_files.log: the file does not exist"]),
    ("future schema", {"schema_version": 2}, [], ["schema_version:"]),
    ("no assumptions key", {}, ["assumptions"], ["assumptions: is required but missing"]),
    ("seed too large to stay exact in JSON", {"seed": 2**53}, [], ["seed:", "less than 9007199254740992"]),
    ("window longer than ten years", {"window": {"days": 4000}}, [], ["window.days:", "less than or equal to 3650"]),
    ("too many runs", {"monte_carlo": {"runs": 200000}}, [], ["monte_carlo.runs:", "less than or equal to 100000"]),
]


@pytest.mark.parametrize(("label", "changes", "remove", "expected"), BROKEN, ids=[case[0] for case in BROKEN])
def test_a_broken_scenario_is_refused_in_plain_words(
    write_scenario: ScenarioWriter, label: str, changes: dict[str, Any], remove: list[str], expected: list[str]
) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_scenario(changes, remove=remove))
    text = "\n".join(caught.value.problems)
    for fragment in expected:
        assert fragment in text, f"{label}: expected {fragment!r} in:\n{text}"
    assert "Traceback" not in text and "pydantic" not in text.lower()


def test_every_problem_is_reported_at_once(write_scenario: ScenarioWriter) -> None:
    path = write_scenario({"seed": -1, "window": {"days": 0}, "monte_carlo": {"runs": 1}})
    with pytest.raises(ScenarioError) as caught:
        load_scenario(path)
    assert len(caught.value.problems) == 3
    assert caught.value.source == "scenario.yaml"


def test_model_problems_are_reported_together(write_scenario: ScenarioWriter) -> None:
    path = write_scenario(
        {"inputs": {"arrival": {"mean_seconds": -5}}, "input_files": {"log": "nope.csv"}, **VARY_TYPO}
    )
    with pytest.raises(ScenarioError) as caught:
        load_scenario(path)
    assert len(caught.value.problems) == 3


VALID_TEXT = """\
schema_version: 1
name: Raw text
model: reference.single_server_queue
seed: 3
window: {start: START, days: 2}
monte_carlo: {runs: 2}
inputs:
  arrival: {dist: fixed, mean_seconds: 10}
  service: {dist: fixed, mean_seconds: 5}
assumptions: []
data_sources: []
"""


def test_a_timestamp_may_be_quoted_or_not(write_text: Callable[[str], Path]) -> None:
    plain = load_scenario(write_text(VALID_TEXT.replace("START", "2027-03-01T08:00:00Z")))
    quoted = load_scenario(write_text(VALID_TEXT.replace("START", "'2027-03-01T08:00:00+00:00'")))
    assert plain.scenario.window.start == quoted.scenario.window.start
    assert plain.scenario.window.start.utcoffset() is not None
    assert plain.scenario.window.duration_seconds == 2 * 86400


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        ("2027-03-01", "window.start: needs a time and a time zone"),
        ("2027-03-01 08:00:00", "window.start: needs a time zone"),
    ],
)
def test_a_start_without_a_zone_is_refused(write_text: Callable[[str], Path], start: str, expected: str) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_text(VALID_TEXT.replace("START", start)))
    assert expected in caught.value.problems[0]
    assert "datetime." not in caught.value.problems[0]  # the value is shown the way the user wrote it
    assert "(got 2027-03-01" in caught.value.problems[0]


def test_a_key_written_twice_is_refused(write_text: Callable[[str], Path]) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_text(VALID_TEXT.replace("START", "2027-03-01T08:00:00Z") + "seed: 4\n"))
    assert "the key 'seed' is written twice" in caught.value.problems[0]
    assert "line 12" in caught.value.problems[0]


def test_bad_yaml_names_the_line(write_text: Callable[[str], Path]) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_text("name: ok\nwindow: {start: 1, days: [\n"))
    assert "line" in caught.value.problems[0] and "not valid YAML" in caught.value.problems[0]


def test_a_file_that_is_not_a_scenario(write_text: Callable[[str], Path], tmp_path: Path) -> None:
    with pytest.raises(ScenarioError, match="named fields"):
        load_scenario(write_text("- just\n- a list\n"))
    with pytest.raises(ScenarioError, match="does not exist"):
        load_scenario(tmp_path / "missing.yaml")
    binary = tmp_path / "binary.yaml"
    binary.write_bytes(b"\xff\xfe\x00name")
    with pytest.raises(ScenarioError, match="not UTF-8"):
        load_scenario(binary)


def test_a_valid_scenario_loads_with_its_hashes(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    (tmp_path / "orders.csv").write_text("job,qty\n1,5\n", encoding="utf-8")
    path = write_scenario({"input_files": {"orders": "orders.csv"}})
    loaded = load_scenario(path)
    assert loaded.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert loaded.model.name == "reference.single_server_queue"
    assert [item.name for item in loaded.files] == ["orders"]
    assert loaded.files[0].sha256 == hashlib.sha256(b"job,qty\n1,5\n").hexdigest()
    assert loaded.files[0].size_bytes == 12
    before = loaded.inputs_sha256

    (tmp_path / "orders.csv").write_text("job,qty\n1,6\n", encoding="utf-8")
    after = load_scenario(path)
    assert after.sha256 == loaded.sha256  # the scenario text did not change
    assert after.inputs_sha256 != before  # but an input file did, and the inputs hash shows it
