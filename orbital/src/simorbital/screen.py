"""Close-approach screening: the closest passes between objects, from SGP4 positions.

Method. Distances are sampled every step. A sample lower than its neighbours marks one close
pass; it is then refined on a grid of step/10, again on step/100, and finished with a parabola
through the three lowest squared distances, which lands within metres of the true minimum of
the SGP4 positions. Only samples that could hide a pass under the limit are refined: two
objects cannot close faster than twice the escape speed at the lowest orbit, so a sample more
than that speed times half a step above the limit is safe to skip.

What this is not. TLE and SGP4 positions are good to about a kilometre at the element date and
worse every day after. The result is "the closest distance these elements give", never a
collision probability, and it must not be used to decide a manoeuvre.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from sgp4.api import Satrec
from simcore.errors import ModelError

from .frames import Array
from .propagate import positions_teme
from .walker import MU_KM3_S2

MAX_CANDIDATES = 200_000  # close passes refined in one run
FINE_POINTS = 10  # grid points each side of the centre, in each of the two refinement stages

Index = npt.NDArray[np.int64]


@dataclass(frozen=True)
class Approach:
    first: int  # position of the constellation member in the object list
    second: int
    seconds: float  # from the start of the window
    distance_km: float


def _positions_at(sats: Sequence[Satrec], names: Sequence[str], index: Index, jd: float, fraction: Array) -> Array:
    """Positions (C, K, 3): row c holds object ``index[c]`` at the K times ``fraction[c]``."""
    out = np.empty((*fraction.shape, 3), dtype=np.float64)
    for which in np.unique(index).tolist():
        rows = np.nonzero(index == which)[0]
        found = positions_teme(sats[which], jd, fraction[rows].ravel(), names[which])
        out[rows] = found.reshape(len(rows), fraction.shape[1], 3)
    return out


def _stage(
    sats: Sequence[Satrec],
    names: Sequence[str],
    first: Index,
    second: Index,
    jd: float,
    fraction0: float,
    centre: Array,
    half_width: float,
    low: float,
    high: float,
) -> tuple[Array, Array]:
    """Squared distances (C, K) on a fine grid around each centre, and the grid times (C, K)."""
    offsets = np.linspace(-half_width, half_width, 2 * FINE_POINTS + 1)
    times = np.clip(centre[:, None] + offsets[None, :], low, high)
    fraction = fraction0 + times / 86400.0
    apart = _positions_at(sats, names, first, jd, fraction) - _positions_at(sats, names, second, jd, fraction)
    return np.asarray((apart**2).sum(axis=-1), dtype=np.float64), times


def refine(
    sats: Sequence[Satrec],
    names: Sequence[str],
    first: Index,
    second: Index,
    jd: float,
    fraction0: float,
    centre: Array,
    step_seconds: float,
    low: float,
    high: float,
) -> tuple[Array, Array]:
    """(time, distance) of the closest point within one step either side of each centre, kept inside [low, high]."""
    rows = np.arange(len(centre))
    squared, times = _stage(sats, names, first, second, jd, fraction0, centre, step_seconds, low, high)
    best = squared.argmin(axis=1)
    fine = step_seconds / FINE_POINTS
    squared, times = _stage(sats, names, first, second, jd, fraction0, times[rows, best], fine, low, high)
    best = squared.argmin(axis=1)
    when = times[rows, best].copy()
    lowest = squared[rows, best].copy()

    inner = (best > 0) & (best < squared.shape[1] - 1)
    before, after = np.clip(best - 1, 0, None), np.clip(best + 1, None, squared.shape[1] - 1)
    spacing = fine / FINE_POINTS
    even = np.isclose(times[rows, after] - times[rows, best], spacing) & np.isclose(
        times[rows, best] - times[rows, before], spacing
    )
    y0, y1, y2 = squared[rows, before], lowest, squared[rows, after]
    curve = y0 - 2.0 * y1 + y2
    fit = inner & even & (curve > 0.0)  # a parabola needs three evenly spaced points that bend upward
    shift = np.where(fit, (y0 - y2) / np.where(fit, 2.0 * curve, 1.0), 0.0)
    when += shift * spacing
    lowest -= np.where(fit, (y0 - y2) ** 2 / np.where(fit, 8.0 * curve, 1.0), 0.0)
    return when, np.sqrt(np.clip(lowest, 0.0, None))


def closest_approaches(
    sats: Sequence[Satrec],
    names: Sequence[str],
    members: int,
    jd: float,
    fraction0: float,
    seconds: Array,
    step_seconds: float,
    end_seconds: float,
    threshold_km: float,
    member_pairs: bool,
) -> list[Approach]:
    """Every close pass that could be under ``threshold_km`` or be the closest of all, nearest first.

    The first ``members`` objects are the constellation. Each is screened against the objects after
    it in the list: the later members when ``member_pairs`` is set, and everything past the members.
    The search runs from the first sample to ``end_seconds``, the end of the window, so a pass after
    the last sample is found too. A pair still closing at either edge is reported at the edge.
    """
    fraction = fraction0 + seconds / 86400.0
    positions = np.stack([positions_teme(sat, jd, fraction, name) for sat, name in zip(sats, names, strict=True)])
    lowest_radius = float(np.linalg.norm(positions, axis=-1).min())
    margin = math.sqrt(2.0 * MU_KM3_S2 / lowest_radius) * step_seconds  # twice the escape speed, for half a step

    found_first: list[Index] = []
    found_second: list[Index] = []
    found_step: list[Index] = []
    found_distance: list[Array] = []
    closest_sample = math.inf
    for member in range(members):
        start = member + 1 if member_pairs else members
        if start >= len(sats):
            continue
        distance = np.linalg.norm(positions[start:] - positions[member], axis=-1)  # (others, T)
        falling = np.ones(distance.shape, dtype=np.bool_)
        falling[:, 1:] = distance[:, 1:] <= distance[:, :-1]
        rising = np.ones(distance.shape, dtype=np.bool_)
        rising[:, :-1] = distance[:, :-1] < distance[:, 1:]
        closest_sample = min(closest_sample, float(distance.min()))
        other, step = np.nonzero(falling & rising & (distance <= max(threshold_km, closest_sample) + margin))
        found_first.append(np.full(len(other), member, dtype=np.int64))
        found_second.append(other.astype(np.int64) + start)
        found_step.append(step.astype(np.int64))
        found_distance.append(distance[other, step])
    if not found_first:
        return []

    sampled = np.concatenate(found_distance)
    keep = sampled <= max(threshold_km, closest_sample) + margin  # the limit only fell as members were added
    first, second, step = (np.concatenate(found)[keep] for found in (found_first, found_second, found_step))
    if len(first) > MAX_CANDIDATES:
        raise ModelError(
            f"{len(first):,} close passes would need refining (the limit is {MAX_CANDIDATES:,}); "
            "use a shorter window, fewer objects or a lower threshold_km"
        )
    when, distance_km = refine(
        sats, names, first, second, jd, fraction0, seconds[step], step_seconds, float(seconds[0]), end_seconds
    )
    order = np.lexsort((second, first, when, distance_km))
    return [
        Approach(int(first[index]), int(second[index]), float(when[index]), float(distance_km[index]))
        for index in order.tolist()
    ]
