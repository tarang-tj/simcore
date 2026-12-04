"""The picture of a stored coverage run: where the satellites are and what they see, moment by moment.

``view_data`` redraws run 0 of a stored run from its stored scenario. Before anything is drawn the
run is recomputed and compared with the stored numbers, so the picture can never show a study that
differs from the report beside it. ``write_view`` puts one or two runs into a single HTML page that
loads nothing from outside; two runs sit side by side on one timeline.
"""

from __future__ import annotations

import json
import math
import os
from datetime import UTC, timedelta
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np
from simcore.engine import Simulation
from simcore.errors import ModelError, StoreError
from simcore.montecarlo import replication_seed, run_replication
from simcore.scenario import parse_scenario
from simcore.store import RESULTS_FILE, SCENARIO_FILE, read_run

from .constellation import fleet_for_run
from .coverage import grid_points, in_view
from .frames import julian_date
from .propagate import positions_ecef
from .risk import in_outage, pick_failed
from .scene import footprint_deg, left_out, subsolar, visible_from
from .schema import CoverageInputs, WalkerInputs
from .tle import epoch_of
from .walker import EARTH_RADIUS_KM

MAX_FRAMES = 288  # one frame every five minutes of a day
VIEW_SECONDS = 86400.0
MODEL = "orbital.constellation_coverage"
# The three figures the web interface shows large: the median of all runs, by the name the results file uses.
SUMMARY_KEYS = ("longest_gap_minutes", "grid_coverage_fraction", "station_contact_minutes_per_day")


def view_data(run_dir: Path) -> dict[str, Any]:
    """Everything the page draws for one stored run: the first day of run 0, frame by frame."""
    meta, stored = read_run(run_dir)
    results = json.loads(stored[RESULTS_FILE])
    if results["scenario"]["model"] != MODEL:
        raise StoreError(f"{run_dir} is a run of {results['scenario']['model']}; the viewer draws {MODEL} runs only")
    loaded = parse_scenario(
        stored[SCENARIO_FILE].decode("utf-8"), source=run_dir / SCENARIO_FILE, base_dir=Path(meta["scenario_dir"])
    )
    again = run_replication(loaded, 0)
    if dict(again.metrics) != results["replications"][0]["metrics"]:
        raise ModelError(
            f"run 0 of {run_dir.name} no longer gives the stored numbers (the code or an input file has changed), "
            "so a picture of it would not match its report; run the scenario again"
        )
    inputs = loaded.inputs
    assert isinstance(inputs, CoverageInputs)
    scenario = loaded.scenario
    seed = replication_seed(scenario.seed, 0)
    sim = Simulation(start=scenario.window.start, duration_seconds=scenario.window.duration_seconds, seed=seed)
    fleet = fleet_for_run(sim, inputs.constellation, loaded.file_paths())
    failed = set(pick_failed(sim.stream("failures"), inputs.risk.failure_fraction, len(fleet.sats)))

    span = min(VIEW_SECONDS, sim.duration_seconds)
    stride = max(1, math.ceil(span / inputs.step_seconds / MAX_FRAMES))
    seconds = np.arange(0.0, span, inputs.step_seconds * stride)
    jd, fraction0 = julian_date(sim.start)
    alive = [index for index in range(len(fleet.sats)) if index not in failed]
    ecef = positions_ecef(
        [fleet.sats[i] for i in alive], [fleet.names[i] for i in alive], jd, fraction0 + seconds / 86400.0
    )
    delay = inputs.risk.launch_delay
    radius = np.linalg.norm(ecef, axis=-1)
    latitude = np.degrees(np.arcsin(ecef[..., 2] / radius))  # geocentric: fine for a picture, not for surveying
    longitude = np.degrees(np.arctan2(ecef[..., 1], ecef[..., 0]))
    sats = []
    present = np.ones(ecef.shape[:2], dtype=np.bool_)
    for row, index in enumerate(alive):
        if delay is not None and fleet.planes[index] == delay.plane:
            present[row] = seconds >= delay.days * 86400.0
        height = round(float(radius[row].mean() / EARTH_RADIUS_KM), 4)
        sats.append(
            {
                "name": fleet.names[index],
                "plane": fleet.planes[index],
                "lat": [round(float(v), 2) for v in latitude[row]],
                "lon": [round(float(v), 2) for v in longitude[row]],
                "height": height,
                "footprint_deg": round(footprint_deg(inputs.min_elevation_deg, height), 3),
                "present": "".join("1" if flag else "0" for flag in present[row]),
            }
        )
    grid = inputs.grid
    points = []
    grid_seen = np.zeros(len(seconds), dtype=np.int64)  # how many grid points have a satellite, frame by frame
    for lat, lon in grid_points(
        grid.lat_min_deg, grid.lat_max_deg, grid.lon_min_deg, grid.lon_max_deg, grid.resolution_deg
    ):
        seen = in_view(ecef, lat, lon, 0.0, inputs.min_elevation_deg, present) > 0
        grid_seen += seen
        points.append({"lat": round(lat, 4), "lon": round(lon, 4), "seen": "".join("1" if s else "0" for s in seen)})
    stations = []
    for station in inputs.stations:
        count = in_view(ecef, station.lat_deg, station.lon_deg, station.alt_m, station.min_elevation_deg, present)
        out = in_outage(inputs.risk.station_outages, station.name, seconds)
        count[out] = 0
        stations.append(
            {
                "name": station.name,
                "lat": station.lat_deg,
                "lon": station.lon_deg,
                "mask_deg": station.min_elevation_deg,
                "count": [int(v) for v in count],
                "visible": visible_from(
                    ecef, station.lat_deg, station.lon_deg, station.alt_m, station.min_elevation_deg, present, out
                ),
                "out": "".join("1" if flag else "0" for flag in out),
            }
        )
    if isinstance(inputs.constellation, WalkerInputs):
        elements = "designed orbits, no element date"
    else:
        dates = sorted(epoch_of(sat) for sat in fleet.sats)
        elements = f"TLE dates {dates[0]:%Y-%m-%d} to {dates[-1]:%Y-%m-%d}"
    summary = results["summary"]
    moments = [scenario.window.start + timedelta(seconds=float(s)) for s in seconds]
    suns = [subsolar(moment) for moment in moments]
    return {
        "name": scenario.name,
        "run_id": meta["run_id"],
        "seed": str(scenario.seed),
        "run_seed": str(seed),
        "results_sha256": meta["results_sha256"],
        "elements": elements,
        "start": scenario.window.start.isoformat(),
        "frame_times": [moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M") for moment in moments],
        "sun": {"lat": [round(lat, 2) for lat, _ in suns], "lon": [round(lon, 2) for _, lon in suns]},
        "grid_seen": [int(v) for v in grid_seen],
        "sats_up": [int(v) for v in present.sum(axis=0)],
        "study_seconds": sim.duration_seconds,  # the whole window the figures are for
        "shown_seconds": span,  # the part of it the picture covers
        "not_shown": left_out(inputs.risk, span),
        "mask_deg": inputs.min_elevation_deg,
        "failed": sorted(fleet.names[i] for i in failed),
        "sats": sats,
        "points": points,
        "stations": stations,
        "assumptions": list(scenario.assumptions),
        "medians": {
            "Grid coverage (median of all runs)": summary["grid_coverage_fraction"]["median"],
            "Longest gap, minutes (median)": summary["longest_gap_minutes"]["median"],
            "Station contact, minutes a day (median)": summary["station_contact_minutes_per_day"]["median"],
        },
        "runs": int(results["runs"]),
        "summary": {key: summary[key]["median"] for key in SUMMARY_KEYS},
        "report_path": str((run_dir / "report.html").resolve()),
    }


def write_view(run_dirs: list[Path], out: Path) -> Path:
    """One self-contained page for one run, or two runs side by side."""
    if not 1 <= len(run_dirs) <= 2:
        raise StoreError("the viewer shows one run, or two side by side")
    views = [view_data(directory) for directory in run_dirs]
    if len(views) == 2 and views[0]["frame_times"] != views[1]["frame_times"]:
        raise StoreError(
            "the two runs do not share a timeline (different window or step), so they cannot be shown together"
        )
    for view in views:  # a link relative to the page, so the page holds no absolute path and can move with its runs
        relative = os.path.relpath(view.pop("report_path"), out.resolve().parent)
        view["report"] = "/".join(quote(part) for part in Path(relative).parts)
    page = resources.files("simorbital").joinpath("viewer.html").read_text(encoding="utf-8")
    data = json.dumps(views, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )  # no tag can start inside the data
    try:
        out.write_text(page.replace("/*VIEW_DATA*/[]", data), encoding="utf-8")
    except OSError as exc:
        raise StoreError(f"could not write {out}: {exc.strerror or exc}") from None
    return out
