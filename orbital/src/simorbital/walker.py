"""Walker constellations: T satellites in P evenly spaced circular planes.

Plane i of P has its ascending node at  raan_offset + i * raan_spread / P.
Satellite j of S in plane i sits at     anomaly_offset + j * 360 / S + i * F * 360 / T
degrees along the orbit, where T = P * S and F (the phasing, 0 to P - 1) sets how far
neighbouring planes are staggered. raan_spread is 360 for a Walker delta and 180 for a star.

The elements are handed to SGP4 as mean elements with no drag. SGP4 reads the mean motion
in Kozai's convention and adds Earth's oblateness, so the orbit radius it produces differs
from the requested altitude by a few kilometres and wobbles by a few more along the orbit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from sgp4.api import WGS72, Satrec

EARTH_RADIUS_KM = 6378.135  # WGS-72, the constants SGP4 elements are defined against
MU_KM3_S2 = 398600.8
SGP4_EPOCH_JD = 2433281.5  # 1949 December 31 00:00 UT, the zero of sgp4init's epoch argument


@dataclass(frozen=True)
class CircularOrbit:
    name: str
    altitude_km: float
    inclination_deg: float
    raan_deg: float
    anomaly_deg: float  # angle along the orbit from the ascending node, at the epoch


def walker(
    *,
    planes: int,
    sats_per_plane: int,
    altitude_km: float,
    inclination_deg: float,
    phasing: int,
    raan_spread_deg: float = 360.0,
    raan_offset_deg: float = 0.0,
    anomaly_offset_deg: float = 0.0,
) -> list[CircularOrbit]:
    if planes < 1 or sats_per_plane < 1:
        raise ValueError("a constellation needs at least one plane and one satellite per plane")
    if not 0 <= phasing < planes:
        raise ValueError(f"phasing must be a whole number from 0 to planes - 1 ({planes - 1}), got {phasing}")
    total = planes * sats_per_plane
    orbits = []
    for plane in range(planes):
        raan = (raan_offset_deg + plane * raan_spread_deg / planes) % 360.0
        for slot in range(sats_per_plane):
            anomaly = (anomaly_offset_deg + slot * 360.0 / sats_per_plane + plane * phasing * 360.0 / total) % 360.0
            orbits.append(CircularOrbit(f"P{plane + 1}-S{slot + 1}", altitude_km, inclination_deg, raan, anomaly))
    return orbits


def mean_motion_rad_per_min(altitude_km: float) -> float:
    """Two-body mean motion of a circular orbit at this altitude."""
    return math.sqrt(MU_KM3_S2 / (EARTH_RADIUS_KM + altitude_km) ** 3) * 60.0


def satrec_from_orbit(orbit: CircularOrbit, epoch_jd: float, number: int = 1) -> Satrec:
    """An SGP4 object for a circular orbit whose elements hold at ``epoch_jd`` (a Julian date)."""
    sat = Satrec()
    sat.sgp4init(
        WGS72,
        "i",
        number,
        epoch_jd - SGP4_EPOCH_JD,
        0.0,  # no drag: a design study, not a tracked object
        0.0,
        0.0,
        0.0,  # eccentricity
        0.0,  # argument of perigee (undefined for a circle; the anomaly is measured from the node)
        math.radians(orbit.inclination_deg),
        math.radians(orbit.anomaly_deg),
        mean_motion_rad_per_min(orbit.altitude_km),
        math.radians(orbit.raan_deg),
    )
    return sat
