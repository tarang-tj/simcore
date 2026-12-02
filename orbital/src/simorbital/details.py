"""The detail tables of a coverage run: what was broken, the grid points, satellites in view, the pass list.

Each function returns (title, columns, rows) for ``sim.table``. They describe one run only.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC

import numpy as np
import numpy.typing as npt
from sgp4.api import Satrec
from simcore.engine import Simulation

from .frames import Array
from .passes import find_passes
from .schema import RiskInputs, StationInputs

Rows = list[list[str | float | int]]
Table = tuple[str, list[str], Rows]

MAX_GRID_ROWS = 200
MAX_PASS_ROWS = 300
MAX_NAMES_SHOWN = 12
FIRST_DAY_SECONDS = 86400.0
MAX_TEXT = 200  # the core's limit on a table cell or title


def utc_text(sim: Simulation, seconds: float) -> str:
    """A moment of the run as UTC text, whatever zone the scenario's start time was written in."""
    return f"{sim.datetime_at(seconds).astimezone(UTC):%Y-%m-%d %H:%M:%S}"


def short(text: str) -> str:
    """A name cut to fit a table cell."""
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 3] + "..."


def risk_table(failed_names: Sequence[str], risk: RiskInputs) -> Table:
    rows: Rows = []
    if failed_names:
        shown = ", ".join(failed_names[:MAX_NAMES_SHOWN])
        more = len(failed_names) - MAX_NAMES_SHOWN
        text = f"{len(failed_names)}: {shown}" + (f" and {more} more" if more > 0 else "")
        rows.append(["Satellites dead for the whole window", short(text)])
    if risk.launch_delay is not None:
        delay = risk.launch_delay
        rows.append(["Plane launched late", f"plane {delay.plane} is absent for the first {delay.days:g} days"])
    for outage in risk.station_outages:
        rows.append(
            [
                "Station out of service",
                short(
                    f"{outage.station}: {outage.hours:g} hours, starting {outage.start_hours:g} hours into the window"
                ),
            ]
        )
    return "What was broken in this run", ["What", "Detail"], rows


def grid_table(points: Sequence[tuple[float, float]], shares: Sequence[float], longest_gap_s: Sequence[float]) -> Table:
    order = sorted(range(len(points)), key=lambda index: (shares[index], points[index]))[:MAX_GRID_ROWS]
    rows: Rows = [[points[index][0], points[index][1], shares[index], longest_gap_s[index] / 60.0] for index in order]
    title = "Grid points, worst covered first"
    if len(points) > MAX_GRID_ROWS:
        title += f" (the {MAX_GRID_ROWS} worst of {len(points):,})"
    return title, ["Latitude (deg)", "Longitude (deg)", "Share of time covered", "Longest gap (min)"], rows


def in_view_table(station: str, count: npt.NDArray[np.int64], seconds: Array) -> Table:
    """Fewest, average and most satellites in view in each hour of the first simulated day."""
    rows: Rows = []
    hour = np.floor(seconds / 3600.0).astype(np.int64)
    for h in range(24):
        here = count[hour == h]
        if len(here):
            rows.append([h, int(here.min()), float(here.mean()), int(here.max())])
    title = short(f"Satellites in view of {station}, by hour of the first day")
    return title, ["Hour", "Fewest", "Average", "Most"], rows


def pass_table(
    station: StationInputs, sats: Sequence[Satrec], names: Sequence[str], launched_at: Sequence[float], sim: Simulation
) -> Table:
    """Every pass over one station in the first 24 hours, by rise time. Outages are not taken out of this list.

    ``launched_at`` is the time (seconds into the window) from which each satellite exists; a pass that
    rises before its satellite was launched is left out.
    """
    span = min(FIRST_DAY_SECONDS, sim.duration_seconds)
    found = []
    for sat, name, since in zip(sats, names, launched_at, strict=True):
        if since >= span:
            continue
        for one in find_passes(
            sat,
            sim.start,
            span,
            lat_deg=station.lat_deg,
            lon_deg=station.lon_deg,
            alt_m=station.alt_m,
            min_elevation_deg=station.min_elevation_deg,
            name=name,
        ):
            if one.rise_seconds >= since:
                found.append((one.rise_seconds, name, one))
    found.sort(key=lambda item: (item[0], item[1]))
    rows: Rows = [
        [
            short(name),
            utc_text(sim, one.rise_seconds),
            utc_text(sim, one.set_seconds),
            one.duration_seconds / 60.0,
            one.peak_elevation_deg,
            "yes" if one.cut_by_window else "no",
        ]
        for _, name, one in found[:MAX_PASS_ROWS]
    ]
    title = short(f"Passes over {station.name} in the first 24 hours")
    if len(found) > MAX_PASS_ROWS:
        title += f" (the first {MAX_PASS_ROWS} of {len(found):,})"
    columns = ["Satellite", "Rise (UTC)", "Set (UTC)", "Length (min)", "Peak elevation (deg)", "Cut by the window"]
    return title, columns, rows


def element_age_table(sats: Sequence[Satrec], names: Sequence[str], sim: Simulation) -> Table:
    """How old each element set is when the window opens, oldest first. Shown whenever a TLE file is used."""
    from .tle import epoch_of

    aged = sorted(
        ((sim.start - epoch_of(sat)).total_seconds() / 86400.0, name, epoch_of(sat))
        for sat, name in zip(sats, names, strict=True)
    )[::-1]
    rows: Rows = [
        [short(name), f"{epoch.astimezone(UTC):%Y-%m-%d %H:%M}", age] for age, name, epoch in aged[:MAX_GRID_ROWS]
    ]
    title = "Element sets used, oldest first"
    if len(aged) > MAX_GRID_ROWS:
        title += f" (the {MAX_GRID_ROWS} oldest of {len(aged):,})"
    return title, ["Object", "Element date (UTC)", "Age when the window opens (days)"], rows
