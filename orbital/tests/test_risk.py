"""Risk cases: dead satellites, a late plane, a station outage and day sampling.

The model's numbers are compared with the same quantities worked out here from the positions,
so a risk rule that is read but not applied, or applied to the wrong satellites, fails.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from simcore.cli import main
from simcore.errors import ModelError, ScenarioError
from simcore.montecarlo import run_monte_carlo
from simcore.rng import Stream
from simcore.scenario import load_scenario

from simorbital.constellation import walker_fleet
from simorbital.coverage import gap_seconds, gaps_in_blocks, in_view
from simorbital.frames import julian_date
from simorbital.passes import find_passes
from simorbital.propagate import positions_ecef
from simorbital.risk import availability, check_failures, failed_count, in_outage, pick_failed, sampled_days
from simorbital.schema import OutageInputs, WalkerInputs
from simorbital.tle import parse_tle_text

from .conftest import ScenarioWriter

START = datetime(2027, 3, 1, tzinfo=UTC)
EXAMPLES = Path(__file__).parent.parent / "examples"
RISK = EXAMPLES / "risk"
MID_POINT = {"lat_min_deg": 40.0, "lat_max_deg": 40.0, "lon_min_deg": -100.0, "lon_max_deg": -100.0}
MID_STATION = [{"name": "Mid", "lat_deg": 40.0, "lon_deg": -100.0, "min_elevation_deg": 10.0}]


def metrics(path: Path) -> list[dict[str, float]]:
    return [dict(rep.metrics) for rep in run_monte_carlo(load_scenario(path)).replications]


def counts(spec: dict[str, Any], seconds: np.ndarray, lat: float, lon: float, mask: float = 10.0) -> list[np.ndarray]:
    """Satellites in view of a point at each time, one array per satellite of an unturned Walker pattern."""
    fleet = walker_fleet(WalkerInputs(kind="walker", **spec), START, 0.0, 0.0)
    jd, fraction = julian_date(START)
    ecef = positions_ecef(list(fleet.sats), list(fleet.names), jd, fraction + seconds / 86400.0)
    return [in_view(ecef[index : index + 1], lat, lon, 0.0, mask) for index in range(len(fleet.sats))]


# The rules, one at a time -------------------------------------------------------


@pytest.mark.parametrize(
    ("fraction", "total", "lost"),
    [
        (0.0, 24, 0),
        (0.01, 24, 1),
        (0.05, 24, 1),
        (0.1, 24, 2),
        (0.1, 25, 3),
        (0.5, 4, 2),
        (0.02, 100, 2),
        (0.025, 100, 3),
        (0.29, 50, 15),
    ],
)
def test_a_failure_fraction_kills_the_nearest_whole_number_and_never_fewer_than_one(
    fraction: float, total: int, lost: int
) -> None:
    assert failed_count(fraction, total) == lost


def test_the_dead_satellites_are_different_seeded_and_sorted() -> None:
    first = pick_failed(Stream(7, "failures"), 0.25, 40)
    assert first == pick_failed(Stream(7, "failures"), 0.25, 40)
    assert len(first) == 10 and len(set(first)) == 10 and first == sorted(first) and set(first) <= set(range(40))
    assert first != pick_failed(Stream(8, "failures"), 0.25, 40)
    assert pick_failed(Stream(7, "failures"), 0.0, 40) == []
    check_failures(0.5, 4)
    with pytest.raises(ModelError, match="kills 1, which leaves none to simulate"):
        check_failures(0.5, 1)


def test_a_late_plane_is_absent_until_its_delay_has_passed() -> None:
    seconds = np.array([0.0, 86399.0, 86400.0, 90000.0])
    got = availability([1, 1, 2, 2], 2, 1.0, seconds)
    assert got.tolist() == [[True] * 4, [True] * 4, [False, False, True, True], [False, False, True, True]]
    assert availability([1, 2], 1, 1.0, seconds).tolist() == [[False, False, True, True], [True] * 4]


def test_an_outage_covers_its_hours_and_only_its_station() -> None:
    outages = [
        OutageInputs(station="A", start_hours=6.0, hours=12.0),
        OutageInputs(station="A", start_hours=20.0, hours=1.0),
        OutageInputs(station="B", start_hours=0.0, hours=1.0),
    ]
    hours = np.array([5.999, 6.0, 17.999, 18.0, 20.0, 20.999, 21.0, 0.5])
    assert in_outage(outages, "A", hours * 3600.0).tolist() == [False, True, True, False, True, True, False, False]
    assert in_outage(outages, "B", hours * 3600.0).tolist() == [False] * 7 + [True]
    assert not in_outage(outages, "C", hours * 3600.0).any()


def test_sampling_keeps_whole_days_and_gaps_stop_at_the_skipped_days() -> None:
    seconds = np.arange(0.0, 5 * 86400.0, 21600.0)  # every six hours for five days
    kept, ends = sampled_days(seconds, 2)
    assert (kept / 86400.0).tolist() == [0.0, 0.25, 0.5, 0.75, 2.0, 2.25, 2.5, 2.75, 4.0, 4.25, 4.5, 4.75]
    assert ends == [4, 8, 12]
    same, one = sampled_days(seconds, None)
    assert same is seconds and one == [20]
    covered = np.array([True, False, False, False, False, True])
    assert gap_seconds(covered, 10.0) == [40.0]
    assert gaps_in_blocks(covered, [3, 6], 10.0) == [20.0, 20.0]  # two gaps cut by the block edge, not one of 40
    assert gaps_in_blocks(covered, [6], 10.0) == [40.0]


# The rules through the model ------------------------------------------------------


def test_a_failed_satellite_takes_its_contact_with_it(write_scenario: ScenarioWriter) -> None:
    spec = {"planes": 1, "sats_per_plane": 2, "altitude_km": 550.0, "inclination_deg": 30.0, "phasing": 0}
    inputs = {
        "constellation": {**spec, "unknown_start": False},
        "step_seconds": 30.0,
        "grid": {**MID_POINT, "lat_min_deg": 20.0, "lat_max_deg": 20.0},
        "stations": [{**MID_STATION[0], "lat_deg": 20.0}],
        "risk": {"failure_fraction": 0.5},
    }
    seconds = np.arange(0.0, 86400.0, 30.0)
    alone = [float((count > 0).sum()) * 30.0 / 60.0 for count in counts(spec, seconds, 20.0, -100.0)]
    assert abs(alone[0] - alone[1]) > 1.0  # the two satellites do not give the same contact, so the test can tell
    got = metrics(write_scenario({"inputs": inputs, "monte_carlo": {"runs": 12}}))
    assert all(run["satellites_failed"] == 1.0 for run in got)
    survivors = set()
    for run in got:
        match = [i for i in (0, 1) if run["station_contact_minutes_per_day"] == pytest.approx(alone[i], abs=1e-9)]
        assert len(match) == 1, (run, alone)
        survivors.add(match[0])
    assert survivors == {0, 1}  # which one dies changes from run to run

    whole = metrics(write_scenario({"inputs": {**inputs, "risk": {}}, "monte_carlo": {"runs": 2}}, name="whole.yaml"))
    assert whole[0]["satellites_failed"] == 0.0
    assert whole[0]["station_contact_minutes_per_day"] == pytest.approx(alone[0] + alone[1], abs=1e-9)


@pytest.mark.parametrize("late", [1, 2])
def test_a_late_plane_counts_only_after_its_delay(write_scenario: ScenarioWriter, late: int) -> None:
    spec = {"planes": 2, "sats_per_plane": 1, "altitude_km": 550.0, "inclination_deg": 53.0, "phasing": 0}
    inputs = {
        "constellation": {**spec, "unknown_start": False},
        "step_seconds": 30.0,
        "grid": MID_POINT,
        "stations": MID_STATION,
        "risk": {"launch_delay": {"plane": late, "days": 1.0}},
    }
    seconds = np.arange(0.0, 2 * 86400.0, 30.0)
    per_plane = counts(spec, seconds, 40.0, -100.0)
    on_time = per_plane[2 - late] > 0
    delayed = (per_plane[late - 1] > 0) & (seconds >= 86400.0)
    expected = float((on_time | delayed).sum()) * 30.0 / 60.0 / 2.0
    never = float(on_time.sum()) * 30.0 / 60.0 / 2.0
    both = float((on_time | (per_plane[late - 1] > 0)).sum()) * 30.0 / 60.0 / 2.0
    assert never < expected < both  # the delay matters, and so does the plane arriving
    path = write_scenario({"inputs": inputs, "window": {"days": 2}})
    got = metrics(path)[0]
    assert got["station_contact_minutes_per_day"] == pytest.approx(expected, abs=1e-9)
    grid_expected = float(((per_plane[2 - late] >= 1) | ((per_plane[late - 1] >= 1) & (seconds >= 86400.0))).mean())
    assert 0.0 < got["grid_coverage_fraction"] == pytest.approx(grid_expected, abs=1e-12)
    assert got["satellites_failed"] == 0.0


def test_an_outage_removes_the_contact_inside_it_and_nothing_else(write_scenario: ScenarioWriter) -> None:
    fleet = walker_fleet(
        WalkerInputs(kind="walker", planes=1, sats_per_plane=1, altitude_km=550.0, inclination_deg=0.0, phasing=0),
        START,
        0.0,
        0.0,
    )
    passes = find_passes(fleet.sats[0], START, 86400.0, lat_deg=0.0, lon_deg=-100.0, min_elevation_deg=10.0)
    assert len(passes) > 5 and not passes[0].cut_by_window
    hours = (passes[0].set_seconds + 60.0) / 3600.0
    outage = {"risk": {"station_outages": [{"station": "Equator", "start_hours": 0.0, "hours": hours}]}}
    plain = metrics(write_scenario())[0]
    broken = metrics(write_scenario({"inputs": outage}, name="outage.yaml"))[0]
    step_minutes = 10.0 / 60.0
    lost = plain["station_contact_minutes_per_day"] - broken["station_contact_minutes_per_day"]
    assert lost == pytest.approx(passes[0].duration_seconds / 60.0, abs=2 * step_minutes)
    assert broken["station_longest_wait_minutes"] == pytest.approx(passes[1].rise_seconds / 60.0, abs=2 * step_minutes)
    assert broken["station_longest_wait_minutes"] > plain["station_longest_wait_minutes"] + 5.0
    for name in ("grid_coverage_fraction", "worst_point_coverage_fraction", "longest_gap_minutes", "mean_gap_minutes"):
        assert broken[name] == plain[name]  # the grid does not depend on a ground station


def test_sampled_days_are_the_days_simulated(write_scenario: ScenarioWriter) -> None:
    spec = {"planes": 1, "sats_per_plane": 1, "altitude_km": 550.0, "inclination_deg": 0.0, "phasing": 0}
    day = np.arange(0.0, 86400.0, 30.0)
    seconds = np.concatenate([day, 2 * 86400.0 + day])
    covered = counts(spec, seconds, 0.0, -100.0)[0] > 0
    expected_contact = float(covered.sum()) * 30.0 / 60.0 / 2.0
    expected_wait = max(gap_seconds(covered[: len(day)], 30.0) + gap_seconds(covered[len(day) :], 30.0)) / 60.0
    sampled = {"inputs": {"step_seconds": 30.0, "sample_every_days": 2}, "window": {"days": 4}}
    got = metrics(write_scenario(sampled))[0]
    assert got["station_contact_minutes_per_day"] == pytest.approx(expected_contact, abs=1e-9)
    assert got["station_longest_wait_minutes"] == pytest.approx(expected_wait, abs=1e-9)
    # a station that never sees the satellite waits one simulated day, not the two days joined together
    far = [{"name": "Far north", "lat_deg": 80.0, "lon_deg": -100.0, "min_elevation_deg": 10.0}]
    unseen = {"inputs": {**sampled["inputs"], "stations": far, "grid": {"lat_min_deg": 80.0, "lat_max_deg": 80.0}}}
    never = metrics(write_scenario({**sampled, **unseen}, name="never.yaml"))[0]
    assert never["station_longest_wait_minutes"] == 1440.0 and never["longest_gap_minutes"] == 1440.0
    assert never["station_contact_minutes_per_day"] == 0.0
    full = metrics(write_scenario({"inputs": {"step_seconds": 30.0}, "window": {"days": 4}}, name="full.yaml"))[0]
    assert full["station_contact_minutes_per_day"] != got["station_contact_minutes_per_day"]


def test_losing_satellites_never_improves_a_run(write_scenario: ScenarioWriter) -> None:
    design = {
        "constellation": {
            "planes": 3,
            "sats_per_plane": 4,
            "inclination_deg": 53.0,
            "phasing": 1,
            "unknown_start": True,
        },
        "step_seconds": 60.0,
        "grid": MID_POINT,
        "stations": MID_STATION,
    }
    runs = {"monte_carlo": {"runs": 6}}
    whole = metrics(write_scenario({"inputs": design, **runs}))
    broken = metrics(write_scenario({"inputs": {**design, "risk": {"failure_fraction": 0.5}}, **runs}, name="b.yaml"))
    for before, after in zip(whole, broken, strict=True):  # the same seed turns both constellations the same way
        assert after["satellites_failed"] == 6.0
        assert after["grid_coverage_fraction"] < before["grid_coverage_fraction"]
        assert after["station_contact_minutes_per_day"] < before["station_contact_minutes_per_day"]
        assert after["longest_gap_minutes"] >= before["longest_gap_minutes"]


# Refused before run 0 ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("risk", "fragment"),
    [
        (
            {"station_outages": [{"station": "Nowhere", "start_hours": 0.0, "hours": 1.0}]},
            "'Nowhere', which is not one",
        ),
        ({"launch_delay": {"plane": 2, "days": 30.0}}, "risk.launch_delay.plane must be from 1 to 1, got 2"),
        ({"failure_fraction": 0.6}, "failure_fraction"),
        ({"launch_delay": {"plane": 1, "days": 0.0}}, "days"),
        ({"surprise": 1}, "surprise"),
        ({"station_outages": [{"station": "Equator", "start_hours": 0.0, "hours": 0.0}]}, "hours"),
        ({"station_outages": [{"station": "Equator", "start_hours": -1.0, "hours": 2.0}]}, "start_hours"),
    ],
    ids=[
        "unknown-station",
        "plane-out-of-range",
        "too-many-failures",
        "zero-delay",
        "unknown-field",
        "no-length",
        "early",
    ],
)
def test_a_risk_block_that_makes_no_sense_is_refused_at_load(
    write_scenario: ScenarioWriter, risk: dict[str, Any], fragment: str
) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_scenario({"inputs": {"risk": risk}}))
    assert fragment in "\n".join(caught.value.problems), caught.value.problems


def test_what_every_run_would_refuse_is_refused_by_validate(
    write_scenario: ScenarioWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    alone = write_scenario({"inputs": {"risk": {"failure_fraction": 0.5}}}, name="alone.yaml")
    assert main(["validate", str(alone)]) == 2
    assert "kills 1, which leaves none to simulate" in capsys.readouterr().err
    big = {"constellation": {"planes": 10, "sats_per_plane": 50, "inclination_deg": 53.0}, "step_seconds": 1.0}
    assert main(["validate", str(write_scenario({"inputs": big}, name="big.yaml"))]) == 2
    assert "500 satellites x 86,400 time steps is more than this model holds" in capsys.readouterr().err
    sampled = {"inputs": {**big, "sample_every_days": 30}, "window": {"days": 60}}
    assert main(["validate", str(write_scenario(sampled, name="sampled.yaml"))]) == 2
    assert "500 satellites x 172,800 time steps" in capsys.readouterr().err  # two simulated days, not sixty
    assert main(["validate", str(write_scenario())]) == 0


# The detail tables of run 0 ------------------------------------------------------------


def test_the_first_run_lists_what_was_broken_its_grid_and_its_passes(write_scenario: ScenarioWriter) -> None:
    inputs = {
        "constellation": {"sats_per_plane": 2},
        "risk": {
            "failure_fraction": 0.5,
            "station_outages": [{"station": "Equator", "start_hours": 1.0, "hours": 2.0}],
        },
    }
    result = run_monte_carlo(load_scenario(write_scenario({"inputs": inputs})))
    assert result.replications[1].tables == ()
    tables = {table.title: table for table in result.replications[0].tables}
    broken = tables["What was broken in this run"]
    assert broken.rows[0][0] == "Satellites dead for the whole window"
    assert broken.rows[0][1] in ("1: P1-S1", "1: P1-S2")
    assert broken.rows[1] == ("Station out of service", "Equator: 2 hours, starting 1 hours into the window")
    survivor = 1 if broken.rows[0][1] == "1: P1-S1" else 0

    fleet = walker_fleet(
        WalkerInputs(kind="walker", planes=1, sats_per_plane=2, altitude_km=550.0, inclination_deg=0.0, phasing=0),
        START,
        0.0,
        0.0,
    )
    passes = find_passes(fleet.sats[survivor], START, 86400.0, lat_deg=0.0, lon_deg=-100.0, min_elevation_deg=10.0)
    listed = tables["Passes over Equator in the first 24 hours"]
    assert len(listed.rows) == len(passes)
    assert listed.rows[0][0] == fleet.names[survivor]
    assert listed.rows[0][3] == pytest.approx(passes[0].duration_seconds / 60.0, abs=1e-6)
    assert listed.rows[0][4] == pytest.approx(passes[0].peak_elevation_deg, abs=1e-6)
    rise_seconds = int(passes[0].rise_seconds)
    assert (
        listed.rows[0][1]
        == f"2027-03-01 {rise_seconds // 3600:02d}:{rise_seconds % 3600 // 60:02d}:{rise_seconds % 60:02d}"
    )

    grid = tables["Grid points, worst covered first"]
    assert grid.rows == ((0.0, -100.0, result.replications[0].metrics["grid_coverage_fraction"], grid.rows[0][3]),)
    assert grid.rows[0][3] == pytest.approx(result.replications[0].metrics["longest_gap_minutes"])
    hourly = tables["Satellites in view of Equator, by hour of the first day"]
    assert [row[0] for row in hourly.rows] == list(range(24))
    assert all(row[1] <= row[2] <= row[3] <= 1 for row in hourly.rows)
    assert [row[1] for row in listed.rows] == sorted(row[1] for row in listed.rows)
    assert [row[5] for row in listed.rows] == ["yes" if one.cut_by_window else "no" for one in passes]
    set_seconds = int(passes[0].set_seconds)
    assert listed.rows[0][2].endswith(
        f"{set_seconds // 3600:02d}:{set_seconds % 3600 // 60:02d}:{set_seconds % 60:02d}"
    )
    assert listed.rows[0][2] != listed.rows[0][1]
    assert [row[3] for row in hourly.rows[1:3]] == [0, 0]  # the two hours of the outage
    # one satellite survives, so the hourly averages add up to the contact time of the whole day
    contact = result.replications[0].metrics["station_contact_minutes_per_day"]
    assert sum(row[2] for row in hourly.rows) * 60.0 == pytest.approx(contact, abs=1e-6)

    plain = run_monte_carlo(load_scenario(write_scenario(name="plain.yaml")))
    assert "What was broken in this run" not in {table.title for table in plain.replications[0].tables}


def test_grid_points_are_listed_worst_first(write_scenario: ScenarioWriter) -> None:
    band = {
        "lat_min_deg": 0.0,
        "lat_max_deg": 20.0,
        "lon_min_deg": -100.0,
        "lon_max_deg": -100.0,
        "resolution_deg": 10.0,
    }
    result = run_monte_carlo(load_scenario(write_scenario({"inputs": {"grid": band}})))
    rows = next(t for t in result.replications[0].tables if t.title == "Grid points, worst covered first").rows
    assert [row[0] for row in rows] == [20.0, 10.0, 0.0]  # an equatorial orbit sees the equator best
    assert rows[0][2] < rows[1][2] < rows[2][2]
    assert rows[0][2] == result.replications[0].metrics["worst_point_coverage_fraction"]


def test_a_launch_delay_needs_a_walker_constellation() -> None:
    from pydantic import ValidationError

    from simorbital.schema import CoverageInputs

    inputs = {
        "constellation": {"kind": "tle", "file": "elements"},
        "min_elevation_deg": 10.0,
        "step_seconds": 30.0,
        "grid": {**MID_POINT, "resolution_deg": 1.0},
        "stations": MID_STATION,
        "risk": {"launch_delay": {"plane": 1, "days": 30.0}},
    }
    with pytest.raises(ValidationError, match="risk.launch_delay needs a Walker constellation"):
        CoverageInputs.model_validate(inputs)
    del inputs["risk"]
    assert CoverageInputs.model_validate(inputs).risk.failure_fraction == 0.0


def test_an_outage_that_cannot_be_represented_is_refused(
    write_scenario: ScenarioWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    outage = [{"station": "Equator", "start_hours": 0.0, "hours": 2.0}]
    sampled = {"inputs": {"risk": {"station_outages": outage}, "sample_every_days": 2}, "window": {"days": 4}}
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_scenario(sampled))
    assert "risk.station_outages cannot be used with sample_every_days" in "\n".join(caught.value.problems)
    twins = [{"name": "Twin", "lat_deg": float(lat), "lon_deg": -100.0, "min_elevation_deg": 10.0} for lat in (0, 1)]
    same_name = {"stations": twins, "risk": {"station_outages": [{**outage[0], "station": "Twin"}]}}
    with pytest.raises(ScenarioError) as caught:
        load_scenario(write_scenario({"inputs": same_name}, name="twins.yaml"))
    assert "two stations share a name" in "\n".join(caught.value.problems)
    late = {"inputs": {"risk": {"station_outages": [{**outage[0], "start_hours": 24.0}]}}}
    assert main(["validate", str(write_scenario(late, name="late.yaml"))]) == 2
    assert "the outage of Equator starts 24 hours in, after the window has ended" in capsys.readouterr().err
    almost = {"inputs": {"risk": {"station_outages": [{**outage[0], "start_hours": 23.9}]}}}
    assert main(["validate", str(write_scenario(almost, name="almost.yaml"))]) == 0


def test_the_size_limit_counts_the_satellites_that_survive(
    write_scenario: ScenarioWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    fleet = {"planes": 5, "sats_per_plane": 10, "inclination_deg": 53.0}  # 50 x 86,400 steps is over the limit
    whole = {"inputs": {"constellation": fleet, "step_seconds": 1.0}}
    assert main(["validate", str(write_scenario(whole, name="whole.yaml"))]) == 2
    assert "50 satellites x 86,400 time steps" in capsys.readouterr().err
    fewer = {"inputs": {**whole["inputs"], "risk": {"failure_fraction": 0.1}}}  # 45 survive, which fits
    assert main(["validate", str(write_scenario(fewer, name="fewer.yaml"))]) == 0


def test_a_late_plane_is_named_and_its_early_passes_are_left_out(write_scenario: ScenarioWriter) -> None:
    spec = {"planes": 2, "sats_per_plane": 1, "altitude_km": 550.0, "inclination_deg": 53.0, "phasing": 0}
    fleet = walker_fleet(WalkerInputs(kind="walker", **spec), START, 0.0, 0.0)
    where = {"lat_deg": 40.0, "lon_deg": -100.0, "min_elevation_deg": 10.0}
    first, second = (find_passes(sat, START, 86400.0, **where) for sat in fleet.sats)
    launch = second[1].rise_seconds - 60.0  # plane 2 arrives after its first pass and just before its second
    inputs = {
        "constellation": {**spec, "unknown_start": False},
        "step_seconds": 30.0,
        "grid": MID_POINT,
        "stations": MID_STATION,
        "risk": {"launch_delay": {"plane": 2, "days": launch / 86400.0}},
    }
    result = run_monte_carlo(load_scenario(write_scenario({"inputs": inputs})))
    tables = {table.title: table for table in result.replications[0].tables}
    (row,) = tables["What was broken in this run"].rows
    assert row == ("Plane launched late", f"plane 2 is absent for the first {launch / 86400.0:g} days")
    expected = sorted(
        [(one.rise_seconds, "P1-S1") for one in first] + [(one.rise_seconds, "P2-S1") for one in second[1:]]
    )
    listed = tables["Passes over Mid in the first 24 hours"].rows
    assert [row[0] for row in listed] == [name for _, name in expected]
    assert sum(1 for row in listed if row[0] == "P2-S1") == len(second) - 1 >= 1  # only the first pass is dropped


def test_a_failure_study_on_a_tle_fleet_with_long_names_runs(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    from .test_screen import orbit, tle_text

    fleet = {f"LONG NAME SATELLITE {i:04d}": orbit(550.0, 53.0, 0.0, i * 18.0, 91000 + i) for i in range(20)}
    (tmp_path / "fleet.tle").write_text(tle_text(fleet), encoding="ascii")
    path = write_scenario(
        {
            "input_files": {"fleet": "fleet.tle"},
            "inputs": {
                "step_seconds": 60.0,
                "grid": MID_POINT,
                "stations": MID_STATION,
                "risk": {"failure_fraction": 0.5},
            },
        }
    )
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["inputs"]["constellation"] = {"kind": "tle", "file": "fleet"}
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    result = run_monte_carlo(load_scenario(path))
    assert result.replications[0].metrics["satellites_failed"] == 10.0
    titles = [table.title for table in result.replications[0].tables]
    assert titles[:2] == ["What was broken in this run", "Element sets used, oldest first"]
    assert len(result.replications[0].tables[1].rows) == 20  # every element set in the file, dead or alive
    cell = result.replications[0].tables[0].rows[0][1]
    assert (
        isinstance(cell, str)
        and cell.startswith("10: LONG NAME SATELLITE ")
        and len(cell) == 200
        and cell.endswith("...")
    )


# The example files ------------------------------------------------------------------------


def _load(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_risk_cases_are_the_baseline_with_one_thing_broken(capsys: pytest.CaptureFixture[str]) -> None:
    maker = _load(RISK / "make_cases.py")
    baseline_text = (RISK / "baseline.yaml").read_text(encoding="utf-8")
    assert sorted(maker.CASES) == ["delay-030", "delay-090", "delay-180", "fail-01", "fail-05", "fail-10"]
    assert sorted(path.stem for path in RISK.glob("*.yaml")) == ["baseline", *sorted(maker.CASES)]
    base = load_scenario(RISK / "baseline.yaml")
    plain_inputs = base.inputs.model_dump()
    names = {base.scenario.name}
    for key in maker.CASES:
        path = RISK / f"{key}.yaml"
        assert path.read_text(encoding="utf-8") == maker.case_text(baseline_text, key), f"{key}.yaml is out of date"
        case = load_scenario(path)
        changed = case.inputs.model_dump()
        assert changed.pop("risk") != plain_inputs["risk"]
        assert changed == {k: v for k, v in plain_inputs.items() if k != "risk"}
        assert (case.scenario.seed, case.scenario.window, case.scenario.monte_carlo) == (
            base.scenario.seed,
            base.scenario.window,
            base.scenario.monte_carlo,
        )
        assert case.scenario.assumptions[:-1] == base.scenario.assumptions
        names.add(case.scenario.name)
        assert main(["validate", str(path)]) == 0
    assert len(names) == 7
    capsys.readouterr()
    assert load_scenario(RISK / "fail-10.yaml").inputs.model_dump()["risk"]["failure_fraction"] == 0.1
    assert load_scenario(RISK / "delay-090.yaml").inputs.model_dump()["risk"]["launch_delay"] == {
        "plane": 2,
        "days": 90.0,
    }


def test_the_debris_sample_is_synthetic_repeatable_and_readable() -> None:
    maker = _load(EXAMPLES / "make_debris_sample.py")
    text = (EXAMPLES / "debris-sample-synthetic.tle").read_text(encoding="ascii")
    assert text == maker.sample_text()
    sets = parse_tle_text(text, source="debris-sample-synthetic.tle")
    assert len(sets) == 60 and all(one.name.startswith("SYNTHETIC DEBRIS ") for one in sets)
    assert len({one.catalog_number for one in sets}) == 60


def test_the_outage_example_is_the_one_day_example_with_the_station_out() -> None:
    plain = load_scenario(EXAMPLES / "pnw-walker.yaml")
    broken = load_scenario(EXAMPLES / "pnw-walker-outage.yaml")
    changed = broken.inputs.model_dump()
    assert changed.pop("risk")["station_outages"] == [
        {"station": "Bothell, Washington (approximate position)", "start_hours": 6.0, "hours": 12.0}
    ]
    assert changed == {k: v for k, v in plain.inputs.model_dump().items() if k != "risk"}
    assert (broken.scenario.seed, broken.scenario.window, broken.scenario.monte_carlo) == (
        plain.scenario.seed,
        plain.scenario.window,
        plain.scenario.monte_carlo,
    )
    assert broken.scenario.assumptions[:-1] == plain.scenario.assumptions
