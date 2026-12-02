"""Close-approach screening, checked against a brute-force search that shares none of its logic.

The brute force samples the distance between two objects every quarter second over the whole
window and then every millisecond around each low point. It is slow and simple on purpose.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from sgp4.api import Satrec
from sgp4.exporter import export_tle
from simcore.cli import main
from simcore.errors import ScenarioError
from simcore.montecarlo import run_monte_carlo
from simcore.scenario import load_scenario

from simorbital.frames import julian_date
from simorbital.propagate import positions_teme
from simorbital.screen import closest_approaches
from simorbital.walker import CircularOrbit, satrec_from_orbit

START = datetime(2027, 3, 1, tzinfo=UTC)
JD, FRACTION = julian_date(START)
EXAMPLE = Path(__file__).parent.parent / "examples" / "pnw-close-approach.yaml"
SIX_HOURS = 6 * 3600.0


def orbit(altitude: float, inclination: float, raan: float, anomaly: float, number: int = 1) -> Satrec:
    return satrec_from_orbit(CircularOrbit(f"S{number}", altitude, inclination, raan, anomaly), JD + FRACTION, number)


def distance(a: Satrec, b: Satrec, seconds: np.ndarray) -> np.ndarray:
    fraction = FRACTION + seconds / 86400.0
    return np.linalg.norm(positions_teme(a, JD, fraction) - positions_teme(b, JD, fraction), axis=1)


def brute_force(a: Satrec, b: Satrec, duration: float) -> list[tuple[float, float]]:
    """(distance, time) of every low point of the distance between two objects, nearest first."""
    coarse = np.arange(0.0, duration, 0.25)
    d = distance(a, b, coarse)
    lows = np.nonzero((d[1:-1] <= d[:-2]) & (d[1:-1] < d[2:]))[0] + 1
    out = []
    for index in lows.tolist():
        fine = coarse[index] + np.arange(-0.5, 0.5, 0.001)
        near = distance(a, b, fine)
        out.append((float(near.min()), float(fine[near.argmin()])))
    return sorted(out)


def screen(
    sats: list[Satrec], members: int, step: float, threshold: float, pairs: bool = True, duration: float = SIX_HOURS
):
    names = [f"S{index}" for index in range(len(sats))]
    seconds = np.arange(0.0, duration, step)
    return closest_approaches(sats, names, members, JD, FRACTION, seconds, step, duration, threshold, pairs)


# two satellites going opposite ways round, so they meet head-on at about 15 km/s twice an orbit
HEAD_ON = (orbit(550.0, 53.0, 0.0, 10.0, 1), orbit(551.0, 127.0, 0.0, 10.3, 2))
# two satellites in neighbouring planes at nearly the same height
CROSSING = (orbit(550.0, 53.0, 0.0, 0.0, 1), orbit(552.0, 53.0, 40.0, 337.0, 2))


@pytest.mark.parametrize("pair", [HEAD_ON, CROSSING], ids=["head-on", "crossing"])
@pytest.mark.parametrize("step", [30.0, 60.0, 120.0])
def test_every_close_pass_matches_a_brute_force_search(pair: tuple[Satrec, Satrec], step: float) -> None:
    # compare away from the window's edges, where the screen reports the distance at the edge itself
    low, high = 120.0, SIX_HOURS - 240.0
    truth = [one for one in brute_force(*pair, SIX_HOURS) if low < one[1] < high]
    assert len(truth) >= 6
    threshold = (truth[2][0] + truth[3][0]) / 2.0  # exactly three passes are closer than this
    assert truth[3][0] - truth[2][0] > 0.01
    found = [one for one in screen(list(pair), 2, step, threshold) if low < one.seconds < high]
    near = [one for one in found if one.distance_km < threshold]
    assert len(near) == 3
    for one, (true_distance, true_time) in zip(near, truth[:3], strict=True):
        assert one.distance_km == pytest.approx(true_distance, abs=0.002)  # two metres
        assert one.seconds == pytest.approx(true_time, abs=0.002)
        assert (one.first, one.second) == (0, 1)
    assert found[0].distance_km == min(one.distance_km for one in found)


def test_a_fast_pass_between_two_samples_is_not_missed() -> None:
    truth = [one for one in brute_force(*HEAD_ON, SIX_HOURS) if 120.0 < one[1] < SIX_HOURS - 240.0]
    closest, when = truth[0]
    samples = np.arange(0.0, SIX_HOURS, 120.0)
    at_samples = distance(*HEAD_ON, samples)
    nearest_sample = float(at_samples[np.abs(samples - when).argmin()])
    assert nearest_sample > closest + 50.0  # the samples alone would report a far larger distance
    found = screen(list(HEAD_ON), 2, 120.0, closest + 1.0)
    assert sum(1 for one in found if one.distance_km < closest + 1.0) == 1
    assert found[0].distance_km == pytest.approx(closest, abs=0.002)


def test_two_satellites_ten_degrees_apart_in_one_orbit_stay_one_chord_apart() -> None:
    a, b = orbit(550.0, 53.0, 0.0, 0.0), orbit(550.0, 53.0, 0.0, 10.0, 2)
    radius = float(np.linalg.norm(positions_teme(a, JD, np.array([FRACTION])), axis=1)[0])
    chord = 2.0 * radius * math.sin(math.radians(5.0))
    found = screen([a, b], 2, 60.0, 10.0)
    assert found[0].distance_km == pytest.approx(chord, rel=0.01)
    assert 1190.0 < found[0].distance_km < 1225.0  # 2 x 6,928 km x sin(5 degrees) is 1,208 km


def test_only_the_asked_for_pairs_are_screened() -> None:
    member_a, member_b = orbit(550.0, 53.0, 0.0, 0.0, 1), orbit(550.0, 53.0, 0.0, 0.1, 2)  # about 12 km apart
    other_a, other_b = orbit(600.0, 80.0, 90.0, 0.0, 3), orbit(600.0, 80.0, 90.0, 0.01, 4)  # about 1 km apart
    sats = [member_a, member_b, other_a, other_b]
    everything = screen(sats, 2, 60.0, 50.0, duration=3600.0)
    assert (everything[0].first, everything[0].second) == (0, 1)
    assert everything[0].distance_km == pytest.approx(12.1, abs=0.5)
    assert all(one.first < 2 for one in everything)  # the two other objects are never screened against each other
    assert min(one.distance_km for one in everything) > 5.0  # so their 1 km separation is not reported

    catalog_only = screen(sats, 2, 60.0, 50.0, pairs=False, duration=3600.0)
    assert all(one.first < 2 <= one.second for one in catalog_only)
    assert catalog_only[0].distance_km > 40.0
    assert screen([member_a, member_b], 2, 60.0, 50.0, pairs=False) == []


def test_a_pass_after_the_last_sample_is_still_found() -> None:
    duration = 8460.0  # the head-on pair meets about seven seconds before this window closes
    truth = brute_force(*HEAD_ON, duration)
    closest, when = truth[0]
    assert when > duration - 30.0  # after the last 30-second sample
    found = screen(list(HEAD_ON), 2, 30.0, closest + 1.0, duration=duration)
    assert found[0].distance_km == pytest.approx(closest, abs=0.002)
    assert found[0].seconds == pytest.approx(when, abs=0.002)
    assert all(0.0 <= one.seconds <= duration for one in found)


def test_a_pair_already_separating_when_the_window_opens_is_reported_at_the_opening() -> None:
    pair = [
        orbit(550.0, 53.0, 0.0, 0.0, 1),
        orbit(551.0, 127.0, 0.0, 0.3, 2),
    ]  # they met a few seconds before the start
    opening = float(distance(*pair, np.array([0.0]))[0])
    assert opening < float(distance(*pair, np.array([1.0]))[0]) and opening < 100.0
    found = screen(pair, 2, 30.0, 500.0, duration=1800.0)
    assert found[0].seconds == 0.0 and found[0].distance_km == pytest.approx(opening, abs=1e-6)


# Through the model --------------------------------------------------------------------


def tle_text(objects: dict[str, Satrec]) -> str:
    lines: list[str] = []
    for name, sat in objects.items():
        sat.classification, sat.intldesg = "U", "27900A"
        lines += [name, *export_tle(sat)]
    return "\n".join(lines) + "\n"


def approach_scenario(tmp_path: Path, inputs: dict[str, Any], files: dict[str, str] | None = None, **top: Any) -> Path:
    data = {
        "schema_version": 1,
        "name": "Approach test",
        "model": "orbital.close_approach",
        "seed": 5,
        "window": {"start": "2027-03-01T00:00:00Z", "days": 0.25},
        "monte_carlo": {"runs": 2},
        "inputs": inputs,
        "input_files": {name: f"{name}.tle" for name in (files or {})},
        "assumptions": ["A test scenario."],
        "data_sources": [],
        **top,
    }
    for name, text in (files or {}).items():
        (tmp_path / f"{name}.tle").write_text(text, encoding="ascii")
    path = tmp_path / "approach.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


PAIR = {"kind": "walker", "planes": 1, "sats_per_plane": 2, "altitude_km": 550.0, "inclination_deg": 0.0}
PAIR = {**PAIR, "phasing": 0, "unknown_start": False}


def test_the_model_reports_the_nearest_pair_and_how_many_pairs_came_close(tmp_path: Path) -> None:
    # one degree ahead of the first member, and numbered 1 like that member: Walker numbers are not catalog numbers
    follower = tle_text({"FOLLOWER": orbit(550.0, 0.0, 0.0, 1.0, 1)})
    inputs = {"constellation": PAIR, "catalog": {"file": "others"}, "step_seconds": 60.0, "threshold_km": 200.0}
    result = run_monte_carlo(load_scenario(approach_scenario(tmp_path, inputs, {"others": follower})))
    got = dict(result.replications[0].metrics)
    chord = 2.0 * (6378.135 + 550.0) * math.sin(math.radians(0.5))  # about 121 km
    assert got["closest_approach_km"] == pytest.approx(chord, abs=4.0)
    assert got["pairs_under_threshold"] == 1.0 and got["approaches_under_threshold"] >= 1.0
    table, ages = result.replications[0].tables
    assert ages.title == "Element sets used, oldest first" and ages.columns[2] == "Age when the window opens (days)"
    assert ages.rows == (("FOLLOWER", "2027-03-01 00:00", 0.0),)  # only the object read from a file has a date
    assert table.columns == ("Satellite", "Other object", "Which is a", "Time (UTC)", "Distance (km)")
    assert (
        table.title
        == f"Closest passes, nearest first ({len(table.rows)} of the {len(table.rows)} near enough to be refined)"
    )
    assert table.rows[0][:3] == ("P1-S1", "FOLLOWER", "catalog")
    assert table.rows[0][4] == got["closest_approach_km"]
    assert [row[4] for row in table.rows] == sorted(row[4] for row in table.rows)
    # the two members are 13,856 km apart; a pair that far above the limit is not refined, so it is not listed
    assert {row[:3] for row in table.rows} == {("P1-S1", "FOLLOWER", "catalog")}
    assert result.replications[1].tables == ()

    far = {**inputs, "threshold_km": 100.0}
    quiet = dict(
        run_monte_carlo(load_scenario(approach_scenario(tmp_path, far, {"others": follower}))).replications[0].metrics
    )
    assert quiet["pairs_under_threshold"] == 0.0 and quiet["approaches_under_threshold"] == 0.0
    assert quiet["closest_approach_km"] == got["closest_approach_km"]


def test_an_object_is_not_screened_against_itself(tmp_path: Path) -> None:
    x, y, z = (orbit(550.0, 0.0, 0.0, angle, 90001 + i) for i, angle in enumerate((0.0, 5.0, 10.0)))
    files = {"fleet": tle_text({"X": x, "Y": y}), "others": tle_text({"X": x, "Z": z})}
    inputs = {"constellation": {"kind": "tle", "file": "fleet"}, "catalog": {"file": "others"}, "step_seconds": 60.0}
    result = run_monte_carlo(load_scenario(approach_scenario(tmp_path, inputs, files)))
    got = dict(result.replications[0].metrics)
    assert got["closest_approach_km"] == pytest.approx(2.0 * 6928.0 * math.sin(math.radians(2.5)), rel=0.02)  # 604 km
    pairs = {row[:2] for row in result.replications[0].tables[0].rows}
    assert pairs == {("X", "Y"), ("X", "Z"), ("Y", "Z")}


def test_nothing_to_screen_and_stale_elements_are_refused_before_run_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(ScenarioError) as caught:
        load_scenario(approach_scenario(tmp_path, {"constellation": PAIR, "member_pairs": False}))
    assert "there is nothing to screen" in "\n".join(caught.value.problems)

    single = {**PAIR, "sats_per_plane": 1}
    assert main(["validate", str(approach_scenario(tmp_path, {"constellation": single}))]) == 2
    assert "there is no pair of objects to screen" in capsys.readouterr().err

    x = orbit(550.0, 0.0, 0.0, 0.0, 90001)
    only_itself = {"constellation": {"kind": "tle", "file": "fleet"}, "catalog": {"file": "others"}}
    path = approach_scenario(tmp_path, only_itself, {"fleet": tle_text({"X": x}), "others": tle_text({"X": x})})
    assert main(["validate", str(path)]) == 2
    assert "there is no pair of objects to screen" in capsys.readouterr().err

    late = {"window": {"start": "2027-06-01T00:00:00Z", "days": 0.25}}
    inputs = {"constellation": PAIR, "catalog": {"file": "others"}}
    assert main(["validate", str(approach_scenario(tmp_path, inputs, {"others": tle_text({"OLD": x})}, **late))]) == 2
    assert "OLD: its elements are dated 2027-03-01" in capsys.readouterr().err
    missing = {"constellation": PAIR, "catalog": {"file": "nowhere"}}
    assert main(["validate", str(approach_scenario(tmp_path, missing))]) == 2
    assert "the catalog names the file 'nowhere', which is not listed under input_files" in capsys.readouterr().err


def test_the_example_says_its_debris_is_made_up(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", str(EXAMPLE)]) == 0
    assert "valid (30 runs of orbital.close_approach)" in capsys.readouterr().out
    loaded = load_scenario(EXAMPLE)
    (source,) = loaded.scenario.data_sources
    assert source.kind == "synthetic" and source.seed == 20261202 and "Not real debris" in (source.note or "")
    assert any("synthetic" in line and "not real debris" in line for line in loaded.scenario.assumptions)
    assert any("not a miss distance anyone should act on" in line for line in loaded.scenario.assumptions)


def test_a_catalog_object_is_dropped_only_when_it_is_the_very_same_element_set(tmp_path: Path) -> None:
    member = orbit(550.0, 53.0, 0.0, 10.0, 5)
    threat = orbit(551.0, 127.0, 0.0, 10.3, 5)  # a different object that happens to carry the same number
    files = {"fleet": tle_text({"MEMBER": member}), "others": tle_text({"THREAT": threat})}
    inputs = {"constellation": {"kind": "tle", "file": "fleet"}, "catalog": {"file": "others"}, "threshold_km": 100.0}
    got = dict(run_monte_carlo(load_scenario(approach_scenario(tmp_path, inputs, files))).replications[0].metrics)
    assert got["closest_approach_km"] < 60.0 and got["pairs_under_threshold"] == 1.0


def test_the_same_element_set_twice_in_one_file_and_a_study_too_large_are_refused_by_validate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    x = orbit(550.0, 0.0, 0.0, 0.0, 90001)
    twice = {"constellation": {"kind": "tle", "file": "fleet"}}
    assert (
        main(
            [
                "validate",
                str(approach_scenario(tmp_path, twice, {"fleet": tle_text({"X": x}) + tle_text({"X AGAIN": x})})),
            ]
        )
        == 2
    )
    assert "lists the same element set twice (X and X AGAIN)" in capsys.readouterr().err
    big = {"constellation": {**PAIR, "planes": 10, "sats_per_plane": 50, "inclination_deg": 53.0}, "step_seconds": 1.0}
    assert main(["validate", str(approach_scenario(tmp_path, big))]) == 2
    assert "500 satellites x 21,600 time steps is more than this model holds" in capsys.readouterr().err


def test_every_element_set_read_from_a_file_is_listed_with_its_age_oldest_first(tmp_path: Path) -> None:
    def dated(days_old: float, anomaly: float, number: int) -> Satrec:
        return satrec_from_orbit(CircularOrbit("x", 550.0, 0.0, 0.0, anomaly), JD + FRACTION - days_old, number)

    files = {
        "fleet": tle_text({"TWO DAYS": dated(2.0, 0.0, 90001), "FRESH": dated(0.0, 20.0, 90002)}),
        "others": tle_text({"FIVE DAYS": dated(5.0, 40.0, 90003)}),
    }
    inputs = {"constellation": {"kind": "tle", "file": "fleet"}, "catalog": {"file": "others"}, "step_seconds": 60.0}
    result = run_monte_carlo(load_scenario(approach_scenario(tmp_path, inputs, files)))
    ages = next(table for table in result.replications[0].tables if table.title.startswith("Element sets used"))
    assert [(row[0], row[1], round(row[2], 6)) for row in ages.rows] == [
        ("FIVE DAYS", "2027-02-24 00:00", 5.0),
        ("TWO DAYS", "2027-02-27 00:00", 2.0),
        ("FRESH", "2027-03-01 00:00", 0.0),
    ]


def test_an_object_that_comes_down_is_refused_by_validate_for_the_approach_model_too(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from .conftest import verification_tle

    line1, line2 = verification_tle("28872")  # a rocket body dated 2005-11-29 that decays within the hour
    inputs = {"constellation": PAIR, "catalog": {"file": "others"}}
    window = {"window": {"start": "2005-11-29T01:00:00Z", "days": 0.25}}
    path = approach_scenario(tmp_path, inputs, {"others": f"R/B\n{line1}\n{line2}\n"}, **window)
    assert main(["validate", str(path)]) == 2
    said = capsys.readouterr().err
    assert "R/B:" in said and ("decayed" in said or "re-entered" in said)
