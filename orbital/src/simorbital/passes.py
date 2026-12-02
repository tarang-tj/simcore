"""Passes of one satellite over one ground point: rise, peak and set, refined to a fraction of a second.

The window is scanned every ``scan_seconds``; each crossing of the elevation mask is then
pinned down by bisection and the peak by a three-point search. A pass shorter than the scan
step can be missed. A pass already under way at the start of the window, or still under way
at its end, is reported with ``cut_by_window`` set and the window edge as its rise or set.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
from sgp4.api import Satrec

from .frames import Array, elevation_deg, julian_date, site_ecef
from .propagate import positions_ecef

TIME_TOLERANCE_SECONDS = 0.001


@dataclass(frozen=True)
class Pass:
    rise_seconds: float  # seconds from the start of the window
    peak_seconds: float
    set_seconds: float
    peak_elevation_deg: float
    cut_by_window: bool

    @property
    def duration_seconds(self) -> float:
        return self.set_seconds - self.rise_seconds


def find_passes(
    sat: Satrec,
    start: datetime,
    duration_seconds: float,
    *,
    lat_deg: float,
    lon_deg: float,
    alt_m: float = 0.0,
    min_elevation_deg: float = 0.0,
    scan_seconds: float = 20.0,
    name: str = "satellite",
) -> list[Pass]:
    jd, fraction0 = julian_date(start)
    site, up = site_ecef(lat_deg, lon_deg, alt_m)

    def elevation(seconds: Array) -> Array:
        ecef = positions_ecef([sat], [name], jd, fraction0 + seconds / 86400.0)
        return elevation_deg(ecef[0], site, up)

    def at(seconds: float) -> float:
        return float(elevation(np.array([seconds]))[0])

    def crossing(below: float, above: float) -> float:
        """The time between a moment below the mask and a moment above it where the mask is crossed."""
        while abs(above - below) > TIME_TOLERANCE_SECONDS:
            middle = (below + above) / 2.0
            if at(middle) >= min_elevation_deg:
                above = middle
            else:
                below = middle
        return (below + above) / 2.0

    def peak(low: float, high: float) -> float:
        while high - low > TIME_TOLERANCE_SECONDS:
            third = (high - low) / 3.0
            if at(low + third) < at(high - third):
                low += third
            else:
                high -= third
        return (low + high) / 2.0

    times = np.append(np.arange(0.0, duration_seconds, scan_seconds), duration_seconds)
    up_now = elevation(times) >= min_elevation_deg
    passes: list[Pass] = []
    rise: float | None = 0.0 if up_now[0] else None
    cut = bool(up_now[0])
    for index in range(1, len(times)):
        before, after = float(times[index - 1]), float(times[index])
        if up_now[index] and not up_now[index - 1]:
            rise, cut = crossing(before, after), False
        elif not up_now[index] and up_now[index - 1] and rise is not None:
            end = crossing(after, before)
            top = peak(rise, end)
            passes.append(Pass(rise, top, end, at(top), cut))
            rise = None
    if rise is not None:  # still up when the window closes
        top = peak(rise, duration_seconds)
        passes.append(Pass(rise, top, duration_seconds, at(top), True))
    return passes
