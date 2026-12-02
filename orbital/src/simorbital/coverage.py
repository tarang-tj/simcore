"""Coverage of ground points: when at least one satellite is above a minimum elevation.

"Covered" means line of sight above the elevation mask and nothing else: no lighting, no
weather, no sensor quality. Times are sampled every step, so every figure here is good to
about one step, and a pass shorter than one step can be missed entirely.
"""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt

from .frames import Array, site_ecef

Covered = npt.NDArray[np.bool_]


def in_view(
    ecef_km: Array,
    lat_deg: float,
    lon_deg: float,
    alt_m: float,
    min_elevation_deg: float,
    available: Covered | None = None,
) -> npt.NDArray[np.int64]:
    """For positions (S, T, 3): how many satellites are above the mask at this point, at each of the T times.

    ``available`` (S, T) marks the satellites that exist at each time; one that is not there is not counted.
    """
    site, up = site_ecef(lat_deg, lon_deg, alt_m)
    # Elevation >= mask is the same as  (line of sight . up) >= sin(mask) x |line of sight|.  Squaring both
    # sides (valid because the mask is never below the horizon) avoids a square root and an arcsine for
    # every satellite at every time, which is where a large study spends its time.
    upward = ecef_km @ up - float(site @ up)
    distance2 = np.einsum("stk,stk->st", ecef_km, ecef_km) - 2.0 * (ecef_km @ site) + float(site @ site)
    sine = math.sin(math.radians(min_elevation_deg))
    above = (upward >= 0.0) & (upward * upward >= (sine * sine) * distance2)
    if available is not None:
        above &= available
    return np.asarray(above.sum(axis=0), dtype=np.int64)


def covered_times(
    ecef_km: Array,
    lat_deg: float,
    lon_deg: float,
    alt_m: float,
    min_elevation_deg: float,
    available: Covered | None = None,
) -> Covered:
    """For positions (S, T, 3): at each of the T times, is any satellite above the mask at this point?"""
    return np.asarray(in_view(ecef_km, lat_deg, lon_deg, alt_m, min_elevation_deg, available) > 0, dtype=np.bool_)


def gap_seconds(covered: Covered, step_seconds: float) -> list[float]:
    """Length of every stretch with no coverage. A gap cut off by the window edge is counted as seen."""
    gaps: list[float] = []
    run = 0
    for flag in covered.tolist():
        if flag:
            if run:
                gaps.append(run * step_seconds)
            run = 0
        else:
            run += 1
    if run:
        gaps.append(run * step_seconds)
    return gaps


def gaps_in_blocks(covered: Covered, ends: list[int], step_seconds: float) -> list[float]:
    """Gaps measured inside each block of times (``ends`` holds the index just past each block)."""
    gaps: list[float] = []
    start = 0
    for end in ends:
        gaps.extend(gap_seconds(covered[start:end], step_seconds))
        start = end
    return gaps


def grid_points(
    lat_min: float, lat_max: float, lon_min: float, lon_max: float, resolution_deg: float
) -> list[tuple[float, float]]:
    """Points every ``resolution_deg`` from the south-west corner, both edges included when they fit."""
    n_lat = math.floor((lat_max - lat_min) / resolution_deg + 1e-9) + 1
    n_lon = math.floor((lon_max - lon_min) / resolution_deg + 1e-9) + 1
    return [(lat_min + i * resolution_deg, lon_min + j * resolution_deg) for i in range(n_lat) for j in range(n_lon)]
