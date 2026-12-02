"""The coverage model run through the core: do the numbers in the results come from the geometry?"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from simcore.cli import main
from simcore.errors import ScenarioError, SimcoreError
from simcore.montecarlo import results_dict, results_sha256, run_monte_carlo
from simcore.scenario import load_scenario
from simcore.store import META_FILE, replay, save_run

from simorbital.frames import julian_date
from simorbital.passes import find_passes
from simorbital.walker import CircularOrbit, satrec_from_orbit

from .conftest import ScenarioWriter, verification_tle

START = datetime(2027, 3, 1, tzinfo=UTC)
EXAMPLE = Path(__file__).parent.parent / "examples" / "pnw-walker.yaml"


def metrics(path: Path) -> list[dict[str, float]]:
    return [dict(rep.metrics) for rep in run_monte_carlo(load_scenario(path)).replications]


def test_the_model_reports_what_the_pass_finder_finds(write_scenario: ScenarioWriter) -> None:
    """One equatorial satellite over one equator point: the model samples every 10 s, the pass finder
    refines to a millisecond. Two code paths, one answer, to within the sampling step."""
    jd, fraction = julian_date(START)
    sat = satrec_from_orbit(CircularOrbit("eq", 550.0, 0.0, 0.0, 0.0), jd + fraction)
    passes = find_passes(sat, START, 86400.0, lat_deg=0.0, lon_deg=-100.0, min_elevation_deg=10.0)
    contact = sum(p.duration_seconds for p in passes)
    waits = [passes[0].rise_seconds, 86400.0 - passes[-1].set_seconds]
    waits += [b.rise_seconds - a.set_seconds for a, b in zip(passes, passes[1:], strict=False)]

    runs = metrics(write_scenario())
    assert runs[0] == runs[1]  # nothing is random when the start is known
    got = runs[0]
    step = 10.0
    assert got["station_contact_minutes_per_day"] == pytest.approx(contact / 60.0, abs=len(passes) * step / 60.0)
    assert got["grid_coverage_fraction"] == pytest.approx(contact / 86400.0, abs=len(passes) * step / 86400.0)
    assert got["worst_point_coverage_fraction"] == got["grid_coverage_fraction"]  # the grid is that one point
    assert got["station_longest_wait_minutes"] == pytest.approx(max(waits) / 60.0, abs=2 * step / 60.0)
    assert got["longest_gap_minutes"] == got["station_longest_wait_minutes"]
    assert got["mean_gap_minutes"] == pytest.approx(sum(waits) / len(waits) / 60.0, abs=2 * step / 60.0)
    assert 80.0 < got["station_longest_wait_minutes"] < 100.0 and 110.0 < got["station_contact_minutes_per_day"] < 125.0


def test_window_length_and_masks_reach_the_model(write_scenario: ScenarioWriter) -> None:
    one_day = metrics(write_scenario())[0]
    two_days = metrics(write_scenario({"window": {"days": 2}}, name="two.yaml"))[0]
    # contact per day stays the same over a longer window; it is not a total
    assert two_days["station_contact_minutes_per_day"] == pytest.approx(
        one_day["station_contact_minutes_per_day"], rel=0.05
    )
    steep_station = {"stations": [{"name": "Equator", "lat_deg": 0.0, "lon_deg": -100.0, "min_elevation_deg": 40.0}]}
    steep = metrics(write_scenario({"inputs": steep_station}, name="steep.yaml"))[0]
    assert steep["station_contact_minutes_per_day"] < 0.4 * one_day["station_contact_minutes_per_day"]
    assert steep["grid_coverage_fraction"] == one_day["grid_coverage_fraction"]  # the grid mask did not change
    grid_mask = metrics(write_scenario({"inputs": {"min_elevation_deg": 40.0}}, name="grid.yaml"))[0]
    assert grid_mask["grid_coverage_fraction"] < 0.4 * one_day["grid_coverage_fraction"]
    assert grid_mask["station_contact_minutes_per_day"] == one_day["station_contact_minutes_per_day"]
    higher = metrics(write_scenario({"inputs": {"constellation": {"altitude_km": 1200.0}}}, name="high.yaml"))[0]
    assert higher["grid_coverage_fraction"] > 1.5 * one_day["grid_coverage_fraction"]  # a higher satellite sees more


def test_a_place_never_in_view_reports_the_whole_window_as_one_gap(write_scenario: ScenarioWriter) -> None:
    far_north = {
        "lat_min_deg": 70.0,
        "lat_max_deg": 72.0,
        "lon_min_deg": 10.0,
        "lon_max_deg": 11.0,
        "resolution_deg": 1.0,
    }
    got = metrics(write_scenario({"inputs": {"grid": far_north}}))[0]
    assert got["grid_coverage_fraction"] == 0.0 and got["worst_point_coverage_fraction"] == 0.0
    assert got["longest_gap_minutes"] == 1440.0 and got["mean_gap_minutes"] == 1440.0


def test_the_worst_point_is_the_one_farthest_from_the_orbit(write_scenario: ScenarioWriter) -> None:
    strip = {
        "lat_min_deg": 0.0,
        "lat_max_deg": 12.0,
        "lon_min_deg": -100.0,
        "lon_max_deg": -100.0,
        "resolution_deg": 6.0,
    }
    whole = metrics(write_scenario({"inputs": {"grid": strip}}))[0]
    at = {}
    for lat in (0.0, 6.0, 12.0):
        point = {**strip, "lat_min_deg": lat, "lat_max_deg": lat}
        at[lat] = metrics(write_scenario({"inputs": {"grid": point}}, name=f"lat{lat}.yaml"))[0][
            "grid_coverage_fraction"
        ]
    assert at[0.0] > at[6.0] > at[12.0] > 0.0
    assert whole["worst_point_coverage_fraction"] == at[12.0]
    import math

    weights = {lat: math.cos(math.radians(lat)) for lat in at}  # points nearer the pole stand for less ground
    expected = sum(at[lat] * weights[lat] for lat in at) / sum(weights.values())
    assert whole["grid_coverage_fraction"] == pytest.approx(expected, rel=1e-12)
    assert whole["grid_coverage_fraction"] != pytest.approx(sum(at.values()) / 3, rel=1e-6)  # not a plain average


def test_an_unknown_start_is_random_but_repeatable(write_scenario: ScenarioWriter) -> None:
    changes: dict[str, Any] = {
        "monte_carlo": {"runs": 4},
        "inputs": {
            "constellation": {
                "unknown_start": True,
                "inclination_deg": 30.0,
                "planes": 2,
                "sats_per_plane": 2,
                "phasing": 1,
            }
        },
    }
    path = write_scenario(changes)
    first = run_monte_carlo(load_scenario(path))
    waits = {rep.metrics["station_longest_wait_minutes"] for rep in first.replications}
    assert len(waits) > 1  # the runs differ
    again = run_monte_carlo(load_scenario(path))
    assert results_sha256(results_dict(first)) == results_sha256(results_dict(again))
    other_seed = run_monte_carlo(load_scenario(write_scenario({**changes, "seed": 6}, name="seed6.yaml")))
    assert results_sha256(results_dict(other_seed)) != results_sha256(results_dict(first))


# A constellation from an element file ------------------------------------------------


def tle_scenario(write_scenario: ScenarioWriter, tmp_path: Path, start: str, text: str | None = None) -> Path:
    line1, line2 = verification_tle("28057")  # CBERS 2, elements dated 2006-06-26
    (tmp_path / "cbers.tle").write_text(text if text is not None else f"CBERS 2\n{line1}\n{line2}\n", encoding="ascii")
    polar = {"lat_min_deg": 60.0, "lat_max_deg": 60.0, "lon_min_deg": 10.0, "lon_max_deg": 10.0, "resolution_deg": 1.0}
    source = {
        "name": "CBERS 2 elements",
        "kind": "real",
        "origin": "SGP4 verification set published with Revisiting Spacetrack Report #3, as shipped in sgp4 2.27",
        "fetched_at": "2026-12-02T00:00:00Z",
    }
    return write_scenario(
        {
            "window": {"start": start, "days": 1},
            "input_files": {"elements": "cbers.tle"},
            "data_sources": [source],
            "inputs": {"constellation": {"kind": "tle", "file": "elements"}, "grid": polar, "step_seconds": 20.0},
        }
    )


def without_walker_fields(path: Path) -> Path:
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["inputs"]["constellation"] = {key: data["inputs"]["constellation"][key] for key in ("kind", "file")}
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_a_tle_constellation_runs_and_its_file_is_recorded(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    path = without_walker_fields(tle_scenario(write_scenario, tmp_path, "2006-06-27T00:00:00Z"))
    result = run_monte_carlo(load_scenario(path))
    got = dict(result.replications[0].metrics)
    # a sun-synchronous satellite at 778 km passes within sight of 60 north several times a day
    assert 0.01 < got["grid_coverage_fraction"] < 0.08 and 200.0 < got["longest_gap_minutes"] < 1000.0
    directory = save_run(result, tmp_path / "runs")
    meta = json.loads((directory / META_FILE).read_text(encoding="utf-8"))
    assert meta["input_files"][0]["name"] == "elements" and meta["code"]["model_package"] == "simorbital"
    assert replay(directory).identical
    (tmp_path / "cbers.tle").write_text("changed\n", encoding="ascii")
    with pytest.raises(SimcoreError):  # the stored run names the file it used; a changed file no longer reads
        replay(directory)


def test_old_elements_are_refused(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    path = without_walker_fields(tle_scenario(write_scenario, tmp_path, "2027-03-01T00:00:00Z"))
    with pytest.raises(SimcoreError) as caught:
        run_monte_carlo(load_scenario(path))
    message = str(caught.value)
    assert "CBERS 2: its elements are dated 2006-06-26" in message and "max_element_age_days is 14" in message


def test_a_bad_element_file_or_a_missing_name_is_explained(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    line1, line2 = verification_tle("28057")
    broken = f"{line1[:20]}9{line1[21:]}\n{line2}\n"
    path = without_walker_fields(tle_scenario(write_scenario, tmp_path, "2006-06-27T00:00:00Z", text=broken))
    with pytest.raises(SimcoreError, match="cbers.tle, line 1: the checksum does not match"):
        run_monte_carlo(load_scenario(path))
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["inputs"]["constellation"]["file"] = "missing"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    with pytest.raises(SimcoreError, match="names the file 'missing', which is not listed under input_files"):
        run_monte_carlo(load_scenario(path))


# Inputs and limits ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        ({"constellation": {"altitude_km": 150.0}}, "altitude_km"),
        ({"constellation": {"phasing": 1}}, "phasing must be from 0 to planes - 1 (0), got 1"),
        ({"constellation": {"kind": "ring"}}, "constellation"),
        ({"min_elevation_deg": 90.0}, "min_elevation_deg"),
        ({"step_seconds": 0.5}, "step_seconds"),
        ({"grid": {"lat_max_deg": -5.0}}, "lat_min at or below lat_max"),
        ({"stations": []}, "stations"),
        ({"extra_field": 1}, "extra_field"),
    ],
    ids=["too-low", "phasing", "unknown-kind", "mask-90", "tiny-step", "grid-order", "no-station", "unknown-field"],
)
def test_bad_inputs_are_refused_before_anything_runs(
    write_scenario: ScenarioWriter, changes: dict[str, Any], fragment: str
) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_scenario({"inputs": changes}))
    assert fragment in "\n".join(caught.value.problems), caught.value.problems


def test_a_study_too_large_for_memory_is_refused_plainly(write_scenario: ScenarioWriter) -> None:
    big = {"constellation": {"planes": 10, "sats_per_plane": 50, "inclination_deg": 53.0}, "step_seconds": 1.0}
    with pytest.raises(SimcoreError, match="500 satellites x 86,400 time steps is more than this model holds"):
        run_monte_carlo(load_scenario(write_scenario({"inputs": big})))
    fine = {
        "lat_min_deg": -60.0,
        "lat_max_deg": 60.0,
        "lon_min_deg": -180.0,
        "lon_max_deg": 180.0,
        "resolution_deg": 1.0,
    }
    with pytest.raises(SimcoreError, match="the grid has 43,681 points; the limit is 5,000"):
        run_monte_carlo(load_scenario(write_scenario({"inputs": {"grid": fine}}, name="grid.yaml")))


# The worked example ----------------------------------------------------------------


def test_the_example_is_valid_and_says_what_it_is(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", str(EXAMPLE)]) == 0
    assert "valid (30 runs of orbital.constellation_coverage)" in capsys.readouterr().out
    loaded = load_scenario(EXAMPLE)
    assert any("not a real system" in line for line in loaded.scenario.assumptions)
    assert loaded.scenario.data_sources == []  # nothing in it is measured data


def test_run_and_replay_from_the_command_line(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", str(write_scenario()), "--out", str(tmp_path / "runs")]) == 0
    out = capsys.readouterr().out
    assert "station_contact_minutes_per_day (min/day): median" in out
    directory = next((tmp_path / "runs").iterdir())
    assert main(["replay", str(directory)]) == 0
    assert "identical" in capsys.readouterr().out


def test_two_satellites_give_twice_the_contact_of_one(write_scenario: ScenarioWriter) -> None:
    one = metrics(write_scenario())[0]
    pair = {"constellation": {"sats_per_plane": 2}}  # the second sits half an orbit behind the first
    two = metrics(write_scenario({"inputs": pair}, name="two-sats.yaml"))[0]
    assert two["station_contact_minutes_per_day"] == pytest.approx(2 * one["station_contact_minutes_per_day"], rel=0.08)
    assert two["station_longest_wait_minutes"] == pytest.approx(one["station_longest_wait_minutes"] / 2, rel=0.12)


def test_an_object_that_comes_down_in_the_window_is_refused_by_validate(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    line1, line2 = verification_tle("28872")  # a rocket body dated 2005-11-29 that decays within the hour
    text = f"R/B\n{line1}\n{line2}\n"
    path = without_walker_fields(tle_scenario(write_scenario, tmp_path, "2005-11-29T01:00:00Z", text=text))
    assert main(["validate", str(path)]) == 2
    said = capsys.readouterr().err
    assert "R/B:" in said and ("decayed" in said or "re-entered" in said)
