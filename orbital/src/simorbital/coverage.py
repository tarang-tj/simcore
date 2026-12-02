"""Coverage of ground points: when at least one satellite is above a minimum elevation.

"Covered" means line of sight above the elevation mask and nothing else: no lighting, no
weather, no sensor quality. Times are sampled every step, so every figure here is good to
about one step, and a pass shorter than one step can be missed entirely.
"""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt

from .frames import Array, elevation_deg, site_ecef

Covered = npt.NDArray[np.bool_]


def covered_times(ecef_km: Array, lat_deg: float, lon_deg: float, alt_m: float, min_elevation_deg: float) -> Covered:
    """For positions (S, T, 3): at each of the T times, is any satellite above the mask at this point?"""
    site, up = site_ecef(lat_deg, lon_deg, alt_m)
    above = elevation_deg(ecef_km, site, up) >= min_elevation_deg
    return np.asarray(above.any(axis=0), dtype=np.bool_)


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


def grid_points(
    lat_min: float, lat_max: float, lon_min: float, lon_max: float, resolution_deg: float
) -> list[tuple[float, float]]:
    """Points every ``resolution_deg`` from the south-west corner, both edges included when they fit."""
    n_lat = math.floor((lat_max - lat_min) / resolution_deg + 1e-9) + 1
    n_lon = math.floor((lon_max - lon_min) / resolution_deg + 1e-9) + 1
    return [(lat_min + i * resolution_deg, lon_min + j * resolution_deg) for i in range(n_lat) for j in range(n_lon)]
