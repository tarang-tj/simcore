"""Positions of many satellites at many times, in the non-rotating (TEME) and Earth-fixed frames."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from sgp4.api import Satrec

from .errors import PropagationError
from .frames import Array, gmst_rad, teme_to_ecef

EARTH_RADIUS_KM = 6378.135
LOWEST_RADIUS_KM = EARTH_RADIUS_KM + 80.0  # nothing stays in orbit below about 80 km
FARTHEST_RADIUS_KM = 1.0e6  # well past the Moon; SGP4 is not a model for anything out there

_SGP4_ERRORS = {
    1: "the eccentricity went out of range",
    2: "the mean motion went negative",
    3: "the perturbed eccentricity went out of range",
    4: "the orbit's size went negative",
    5: "the orbit dips below the surface",
    6: "the orbit has decayed",
}


def positions_teme(sat: Satrec, jd: float, fraction: Array, name: str = "satellite") -> Array:
    """Positions (T, 3) in km for one satellite. Raises PropagationError if SGP4 fails at any time."""
    errors, position, _ = sat.sgp4_array(np.full(fraction.shape, jd), fraction)
    if np.any(errors != 0):
        first = int(np.argmax(errors != 0))
        code = int(errors[first])
        minutes = ((jd - sat.jdsatepoch) + (float(fraction[first]) - sat.jdsatepochF)) * 1440.0
        reason = _SGP4_ERRORS.get(code, f"SGP4 error {code}")
        raise PropagationError(f"{name}: {reason} {minutes:,.0f} minutes from its element epoch")
    checked: Array = np.asarray(position, dtype=np.float64)
    # SGP4 does not always flag an object that has come down: past decay it can return a position
    # under the ground or millions of kilometres away with no error. So the positions are checked too.
    radius = np.linalg.norm(checked, axis=-1)
    bad = ~np.isfinite(radius) | (radius < LOWEST_RADIUS_KM) | (radius > FARTHEST_RADIUS_KM)
    if np.any(bad):
        first = int(np.argmax(bad))
        minutes = ((jd - sat.jdsatepoch) + (float(fraction[first]) - sat.jdsatepochF)) * 1440.0
        if radius[first] < LOWEST_RADIUS_KM:
            what = f"is {radius[first] - EARTH_RADIUS_KM:,.0f} km above the surface, so it has re-entered"
        else:
            what = "has no physical position"
        raise PropagationError(f"{name}: {what} {minutes:,.0f} minutes from its element epoch")
    return checked


def positions_ecef(sats: Sequence[Satrec], names: Sequence[str], jd: float, fraction: Array) -> Array:
    """Earth-fixed positions (S, T, 3) in km for S satellites at T times."""
    angle = gmst_rad(jd, fraction)
    teme = np.stack([positions_teme(sat, jd, fraction, name) for sat, name in zip(sats, names, strict=True)])
    return teme_to_ecef(teme, angle)
