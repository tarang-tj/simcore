"""Time and frames: Julian dates, sidereal angle, Earth-fixed positions, elevation.

SGP4 gives positions in TEME, a frame that does not turn with the Earth. Coverage needs
Earth-fixed positions, so they are rotated by the Greenwich sidereal angle (IAU 1982, the
model SGP4 itself is built around). Two things are left out and stated here once:

- UTC is used where UT1 belongs. They differ by under 0.9 s, which moves a ground point
  by up to about 0.4 km at the equator.
- Polar motion is ignored (about 10 m on the ground).

Both are far below the footprint of a satellite and the time step of a coverage study.
They are not good enough for pointing an antenna.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[np.float64]

WGS84_A_KM = 6378.137
WGS84_F = 1.0 / 298.257223563
UNIX_EPOCH_JD = 2440587.5
_UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def julian_date(when: datetime) -> tuple[float, float]:
    """(whole part, day fraction) of the Julian date, kept apart so no precision is lost."""
    if when.utcoffset() is None:
        raise ValueError("the time needs a time zone")
    delta = when - _UNIX_EPOCH
    return UNIX_EPOCH_JD + delta.days, (delta.seconds + delta.microseconds / 1e6) / 86400.0


def gmst_rad(jd: float, fraction: Array) -> Array:
    """Greenwich mean sidereal angle in radians (IAU 1982)."""
    t = ((jd - 2451545.0) + fraction) / 36525.0
    seconds = 67310.54841 + (876600.0 * 3600.0 + 8640184.812866) * t + 0.093104 * t**2 - 6.2e-6 * t**3
    return np.asarray(np.mod(seconds * (2.0 * math.pi / 86400.0), 2.0 * math.pi), dtype=np.float64)


def teme_to_ecef(position_km: Array, angle_rad: Array) -> Array:
    """Rotate positions (..., T, 3) about the pole by the sidereal angle for each of the T times."""
    cos, sin = np.cos(angle_rad), np.sin(angle_rad)
    x, y, z = position_km[..., 0], position_km[..., 1], position_km[..., 2]
    return np.stack([cos * x + sin * y, -sin * x + cos * y, z], axis=-1)


def site_ecef(lat_deg: float, lon_deg: float, alt_m: float = 0.0) -> tuple[Array, Array]:
    """(position in km, unit vector pointing straight up) of a point on the WGS-84 ellipsoid."""
    lat, lon = math.radians(lat_deg), math.radians(lon_deg)
    e2 = WGS84_F * (2.0 - WGS84_F)
    prime_vertical = WGS84_A_KM / math.sqrt(1.0 - e2 * math.sin(lat) ** 2)
    height = alt_m / 1000.0
    up = np.array([math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)])
    position = np.array(
        [
            (prime_vertical + height) * up[0],
            (prime_vertical + height) * up[1],
            (prime_vertical * (1.0 - e2) + height) * up[2],
        ]
    )
    return position, up


def elevation_deg(satellite_ecef_km: Array, site_km: Array, up: Array) -> Array:
    """Angle of each satellite position above the local horizon of the site, in degrees."""
    line_of_sight = satellite_ecef_km - site_km
    distance = np.linalg.norm(line_of_sight, axis=-1)
    sine = np.clip((line_of_sight @ up) / distance, -1.0, 1.0)
    return np.asarray(np.degrees(np.arcsin(sine)), dtype=np.float64)
