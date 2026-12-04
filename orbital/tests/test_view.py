"""The viewer page: drawn from a stored run, checked against it, and self-contained."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from simcore.cli import main as simcore_main
from simcore.errors import SimcoreError
from simcore.montecarlo import run_monte_carlo
from simcore.scenario import load_scenario
from simcore.store import RESULTS_FILE, save_run

from simorbital.cli import main
from simorbital.view import view_data, write_view

from .conftest import ScenarioWriter

PAIR = {"constellation": {"planes": 2, "sats_per_plane": 2, "inclination_deg": 53.0}, "step_seconds": 60.0}
MID = {
    "grid": {"lat_min_deg": 40.0, "lat_max_deg": 41.0, "lon_min_deg": -100.0, "lon_max_deg": -100.0},
    "stations": [{"name": "Mid <b>", "lat_deg": 40.0, "lon_deg": -100.0, "min_elevation_deg": 10.0}],
}


def stored(write_scenario: ScenarioWriter, tmp_path: Path, name: str, **risk: object) -> Path:
    inputs = {**PAIR, **MID, "risk": risk}
    path = write_scenario({"inputs": inputs, "name": name}, name=f"{abs(hash(name))}.yaml")
    return save_run(run_monte_carlo(load_scenario(path)), tmp_path / "runs")


def test_the_picture_is_run_0_of_the_stored_study(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    folder = stored(write_scenario, tmp_path, "plain")
    view = view_data(folder)
    results = json.loads((folder / RESULTS_FILE).read_text(encoding="utf-8"))
    frames = len(view["frame_times"])
    assert (
        frames == 288 and view["frame_times"][0] == "2027-03-01 00:00" and view["frame_times"][1] == "2027-03-01 00:05"
    )
    assert [sat["name"] for sat in view["sats"]] == ["P1-S1", "P1-S2", "P2-S1", "P2-S2"] and view["failed"] == []
    assert all(len(sat["lat"]) == len(sat["lon"]) == len(sat["present"]) == frames for sat in view["sats"])
    assert max(abs(v) for sat in view["sats"] for v in sat["lat"]) == pytest.approx(53.0, abs=0.3)  # the inclination
    assert all(1.08 < sat["height"] < 1.09 for sat in view["sats"])  # 550 km up is 1.086 Earth radii
    assert [(p["lat"], p["lon"]) for p in view["points"]] == [(40.0, -100.0), (41.0, -100.0)]
    # the station sits on the first grid point with a lower mask, so it sees a satellite whenever the point does
    station, point = view["stations"][0], view["points"][0]
    assert all(count > 0 for count, seen in zip(station["count"], point["seen"], strict=True) if seen == "1")
    share = point["seen"].count("1") / frames
    assert share == pytest.approx(results["replications"][0]["metrics"]["worst_point_coverage_fraction"], abs=0.02)
    assert (
        view["run_seed"] == results["replications"][0]["seed"]
        and view["results_sha256"] in (folder / "run.json").read_text()
    )
    assert view["elements"] == "designed orbits, no element date"
    assert (
        view["medians"]["Grid coverage (median of all runs)"] == results["summary"]["grid_coverage_fraction"]["median"]
    )


def test_what_was_broken_shows_in_the_picture(write_scenario: ScenarioWriter, tmp_path: Path) -> None:
    broken = view_data(
        stored(
            write_scenario,
            tmp_path,
            "broken",
            failure_fraction=0.25,
            launch_delay={"plane": 2, "days": 0.5},
            station_outages=[{"station": "Mid <b>", "start_hours": 0.0, "hours": 6.0}],
        )
    )
    assert len(broken["failed"]) == 1 and len(broken["sats"]) == 3  # one of four is dead and is not drawn
    late = [sat for sat in broken["sats"] if sat["plane"] == 2]
    assert late and all(sat["present"] == "0" * 144 + "1" * 144 for sat in late)  # plane 2 arrives at noon
    assert all(sat["present"] == "1" * 288 for sat in broken["sats"] if sat["plane"] == 1)
    station = broken["stations"][0]
    assert station["out"] == "1" * 72 + "0" * 216 and set(station["count"][:72]) == {0}  # six hours out of service
    assert max(station["count"][72:]) >= 1


def test_the_page_stands_alone_and_two_runs_go_side_by_side(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = stored(write_scenario, tmp_path, "one")
    second = stored(write_scenario, tmp_path, "two </script><script>alert(1)", failure_fraction=0.25)
    out = tmp_path / "side.html"
    assert main(["view", str(first), str(second), "--out", str(out)]) == 0
    assert f"viewer page: {out}" in capsys.readouterr().out
    page = out.read_text(encoding="utf-8")
    assert "/*VIEW_DATA*/" not in page and page.count("<script>") == 1 and page.count("</script>") == 1
    assert "http://" not in page and "https://" not in page  # nothing is loaded from outside
    data = json.loads(page[page.index("const VIEWS = ") + 14 : page.index(";\nconst RED")])
    assert [view["name"] for view in data] == ["one", "two </script><script>alert(1)"]
    assert data[0]["report"] == f"runs/{first.name}/report.html"  # relative to the page: no absolute path in it
    assert str(tmp_path) not in page


def test_runs_the_viewer_cannot_draw_are_refused_plainly(
    write_scenario: ScenarioWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    one = stored(write_scenario, tmp_path, "one")
    with pytest.raises(SimcoreError, match="one run, or two side by side"):
        write_view([one, one, one], tmp_path / "x.html")
    longer = write_scenario({"inputs": {**PAIR, **MID}, "name": "half", "window": {"days": 0.5}}, name="half.yaml")
    half = save_run(run_monte_carlo(load_scenario(longer)), tmp_path / "runs")
    assert main(["view", str(one), str(half), "--out", str(tmp_path / "x.html")]) == 2
    assert "do not share a timeline" in capsys.readouterr().err
    results = one / RESULTS_FILE
    results.write_text(results.read_text(encoding="utf-8").replace("0.", "0.0", 1), encoding="utf-8")
    assert main(["view", str(one), "--out", str(tmp_path / "x.html")]) == 2
    assert "results.json was changed after the run" in capsys.readouterr().err
    assert not (tmp_path / "x.html").exists()
    core = Path(__file__).parent.parent.parent / "core" / "examples" / "help-desk.yaml"
    assert simcore_main(["run", str(core), "--out", str(tmp_path / "other")]) == 0
    capsys.readouterr()
    assert main(["view", str(next((tmp_path / "other").iterdir())), "--out", str(tmp_path / "x.html")]) == 2
    assert "the viewer draws orbital.constellation_coverage runs only" in capsys.readouterr().err


def test_a_run_that_no_longer_reproduces_is_not_drawn(
    write_scenario: ScenarioWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import simorbital.view as view_module

    folder = stored(write_scenario, tmp_path, "drift")
    real = view_module.run_replication

    def drifted(loaded: object, index: int) -> object:
        rep = real(loaded, index)  # type: ignore[arg-type]
        rep.metrics["grid_coverage_fraction"] += 1e-9  # as if the code had changed since the run
        return rep

    monkeypatch.setattr(view_module, "run_replication", drifted)
    with pytest.raises(SimcoreError, match="no longer gives the stored numbers"):
        view_data(folder)


def test_times_are_shown_in_utc_whatever_zone_the_window_start_is_written_in(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    inputs = {**PAIR, **MID}
    west = {"inputs": inputs, "name": "west", "window": {"start": "2027-02-28T16:00:00-08:00"}}
    result = run_monte_carlo(load_scenario(write_scenario(west, name="west.yaml")))
    view = view_data(save_run(result, tmp_path / "runs"))
    assert view["frame_times"][0] == "2027-03-01 00:00"  # 16:00 at -08:00 is midnight UTC
    passes = next(table for table in result.replications[0].tables if table.title.startswith("Passes over"))
    same = run_monte_carlo(load_scenario(write_scenario({"inputs": inputs, "name": "utc"}, name="utc.yaml")))
    in_utc = next(table for table in same.replications[0].tables if table.title.startswith("Passes over"))
    assert passes.rows == in_utc.rows and passes.rows[0][1].startswith("2027-03-01 ")


def test_two_runs_of_the_same_length_but_different_days_are_not_shown_together(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    inputs = {**PAIR, **MID}
    monday = save_run(
        run_monte_carlo(load_scenario(write_scenario({"inputs": inputs, "name": "a"}, name="a.yaml"))),
        tmp_path / "runs",
    )
    later = {"inputs": inputs, "name": "b", "window": {"start": "2027-03-02T00:00:00Z"}}
    tuesday = save_run(run_monte_carlo(load_scenario(write_scenario(later, name="b.yaml"))), tmp_path / "runs")
    with pytest.raises(SimcoreError, match="do not share a timeline"):
        write_view([monday, tuesday], tmp_path / "x.html")


def test_the_lines_from_a_station_are_the_satellites_the_model_counts(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    plain = view_data(stored(write_scenario, tmp_path, "lines"))
    broken = view_data(
        stored(
            write_scenario,
            tmp_path,
            "lines broken",
            failure_fraction=0.25,
            launch_delay={"plane": 2, "days": 0.5},
            station_outages=[{"station": "Mid <b>", "start_hours": 0.0, "hours": 6.0}],
        )
    )
    for view in (plain, broken):
        station = view["stations"][0]
        frames = len(view["frame_times"])
        assert len(station["visible"]) == frames and station["mask_deg"] == 10.0
        # as many satellites are named in each frame as the stored count says are in view
        assert [len(rows) for rows in station["visible"]] == station["count"]
        for frame, rows in enumerate(station["visible"]):
            assert rows == sorted(set(rows)) and all(0 <= row < len(view["sats"]) for row in rows)
            assert all(view["sats"][row]["present"][frame] == "1" for row in rows)  # never one not launched yet
        assert max(station["count"]) >= 1  # the check above is not about empty lists only
    assert all(rows == [] for rows in broken["stations"][0]["visible"][:72])  # six hours out of service
    # a satellite named as seen from the station is over the grid point the station sits on (higher mask or equal)
    seen_at_point = plain["points"][0]["seen"]
    assert all(seen_at_point[f] == "1" for f, rows in enumerate(plain["stations"][0]["visible"]) if rows)


def test_the_counts_and_medians_the_page_shows_come_with_the_picture(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    folder = stored(write_scenario, tmp_path, "figures", launch_delay={"plane": 2, "days": 0.5})
    view = view_data(folder)
    results = json.loads((folder / RESULTS_FILE).read_text(encoding="utf-8"))
    frames = len(view["frame_times"])
    assert view["grid_seen"] == [sum(point["seen"][f] == "1" for point in view["points"]) for f in range(frames)]
    assert view["sats_up"] == [sum(sat["present"][f] == "1" for sat in view["sats"]) for f in range(frames)]
    assert view["sats_up"][0] == 2 and view["sats_up"][-1] == 4 and max(view["grid_seen"]) >= 1
    assert view["runs"] == results["runs"]
    assert view["summary"] == {
        "longest_gap_minutes": results["summary"]["longest_gap_minutes"]["median"],
        "grid_coverage_fraction": results["summary"]["grid_coverage_fraction"]["median"],
        "station_contact_minutes_per_day": results["summary"]["station_contact_minutes_per_day"]["median"],
    }
    # the cone under a satellite: above a 10 degree mask from 1.086 Earth radii the ground circle is 15 degrees
    assert all(sat["footprint_deg"] == pytest.approx(15.0, abs=0.2) for sat in view["sats"])
    assert len(view["sun"]["lat"]) == len(view["sun"]["lon"]) == frames
    assert view["sun"]["lat"][0] == pytest.approx(-7.8, abs=0.3)  # the first of March: the sun is south of the equator
    assert abs(view["sun"]["lon"][0]) > 175.0 and view["sun"]["lon"][144] == pytest.approx(3.1, abs=0.2)  # noon UTC


def test_the_picture_says_how_much_of_the_study_it_covers_and_what_falls_after_it(
    write_scenario: ScenarioWriter, tmp_path: Path
) -> None:
    one_day = view_data(stored(write_scenario, tmp_path, "one day"))
    assert one_day["study_seconds"] == one_day["shown_seconds"] == 86400.0 and one_day["not_shown"] == []
    inputs = {**PAIR, **MID, "risk": {"launch_delay": {"plane": 2, "days": 2.0}}}
    long = {"inputs": inputs, "name": "three days", "window": {"start": "2027-03-01T00:00:00Z", "days": 3}}
    folder = save_run(run_monte_carlo(load_scenario(write_scenario(long, name="long.yaml"))), tmp_path / "runs")
    view = view_data(folder)
    assert view["study_seconds"] == 3 * 86400.0 and view["shown_seconds"] == 86400.0
    assert view["frame_times"][-1] == "2027-03-01 23:55"  # the first day and no more
    assert len(view["not_shown"]) == 1 and view["not_shown"][0].startswith("plane 2 is launched 2 days late")
    assert set(view["sats_up"]) == {2}  # which is why the picture never shows the plane arriving
