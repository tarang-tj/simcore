"""What the three-dimensional picture needs beyond the flat one, worked out here so the page computes nothing.

Four things: where the sun is overhead at a moment (for day and night on the globe), how wide a
circle of ground a satellite can be seen from above the mask (for the cone under each satellite),
which satellites a station sees at each frame (for the lines from the station), and what the study
holds that falls after the time the picture covers. The third uses the model's own elevation test,
one satellite at a time, so it can never disagree with the stored counts.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

import numpy as np
import numpy.typing as npt

from .coverage import in_view
from .schema import RiskInputs

Array = npt.NDArray[np.float64]
Flags = npt.NDArray[np.bool_]

_J2000 = datetime(2000, 1, 1, 12, tzinfo=UTC)


def _wrap(degrees: float) -> float:
    """An angle brought into -180 to 180."""
    return (degrees + 180.0) % 360.0 - 180.0


def subsolar(when: datetime) -> tuple[float, float]:
    """Latitude and longitude, in degrees, of the point with the sun overhead.

    The low-precision solar position of the Astronomical Almanac (good to about 0.01 degrees between
    1950 and 2050) and the Greenwich mean sidereal angle. UTC is used where UT1 belongs. This is for
    shading a picture: it is approximate and is labelled so on the page.
    """
    if when.utcoffset() is None:  # a time with no zone would be read as this machine's local time
        raise ValueError("the time needs a time zone")
    days = (when.astimezone(UTC) - _J2000).total_seconds() / 86400.0
    mean_longitude = 280.460 + 0.9856474 * days
    anomaly = math.radians(357.528 + 0.9856003 * days)
    ecliptic = math.radians(mean_longitude + 1.915 * math.sin(anomaly) + 0.020 * math.sin(2.0 * anomaly))
    tilt = math.radians(23.439 - 0.0000004 * days)
    right_ascension = math.degrees(math.atan2(math.cos(tilt) * math.sin(ecliptic), math.cos(ecliptic)))
    declination = math.degrees(math.asin(math.sin(tilt) * math.sin(ecliptic)))
    sidereal = 280.46061837 + 360.98564736629 * days
    return declination, _wrap(right_ascension - sidereal)


def footprint_deg(mask_deg: float, height: float) -> float:
    """Angle at the Earth's centre from the point under a satellite to the edge of the ground that sees it.

    ``height`` is the orbit radius in Earth radii. On a round Earth a ground point sees the satellite
    at the mask elevation e when it is  acos(cos(e) / height) - e  away, measured at the centre.
    """
    mask = math.radians(mask_deg)
    return math.degrees(math.acos(math.cos(mask) / height) - mask)


def visible_from(
    ecef_km: Array, lat_deg: float, lon_deg: float, alt_m: float, mask_deg: float, present: Flags, out: Flags
) -> list[list[int]]:
    """For each time, the rows of ``ecef_km`` (S, T, 3) that are above the mask at this place.

    A satellite that does not exist yet is not listed, and nothing is listed while the station is out
    of service: the same rules as the count the picture already carries.
    """
    above = np.stack(
        [
            in_view(ecef_km[row : row + 1], lat_deg, lon_deg, alt_m, mask_deg, present[row : row + 1]) > 0
            for row in range(ecef_km.shape[0])
        ]
    )
    above[:, out] = False
    return [[int(row) for row in np.flatnonzero(above[:, time])] for time in range(above.shape[1])]


def left_out(risk: RiskInputs, shown_seconds: float) -> list[str]:
    """What goes wrong in the study only after the time the picture covers, one plain line each.

    The picture is the first day at most. A plane that arrives later is absent from all of it, and
    an outage that starts later is not on the day strip, so the page says so in these words.
    """
    lines = []
    delay = risk.launch_delay
    if delay is not None and delay.days * 86400.0 >= shown_seconds:
        lines.append(
            f"plane {delay.plane} is launched {delay.days:g} days late, after the time shown, "
            "so its satellites are absent from the whole picture"
        )
    for outage in risk.station_outages:
        if outage.start_hours * 3600.0 >= shown_seconds:
            lines.append(
                f"{outage.station} is out of service for {outage.hours:g} hours from hour "
                f"{outage.start_hours:g}, after the time shown"
            )
    return lines
