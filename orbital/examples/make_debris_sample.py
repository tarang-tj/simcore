"""Write debris-sample-synthetic.tle: made-up objects to screen a constellation against.

    python make_debris_sample.py

These are NOT real objects. Each one is a near-circular orbit drawn at random from the ranges
below with a fixed seed, written as a two-line element set dated at the example's window start.
A real screening needs real elements from a catalog provider, fetched within days of the window.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path

from sgp4.api import WGS72, Satrec
from sgp4.exporter import export_tle
from simcore.rng import Stream
from simorbital.frames import julian_date
from simorbital.walker import SGP4_EPOCH_JD, mean_motion_rad_per_min

SEED = 20261202
COUNT = 60
EPOCH = datetime(2027, 3, 1, tzinfo=UTC)
ALTITUDE_KM = (500.0, 600.0)
INCLINATION_DEG = (30.0, 100.0)
MAX_ECCENTRICITY = 0.005
FIRST_NUMBER = 90001
OUT = Path(__file__).resolve().parent / "debris-sample-synthetic.tle"


def sample_text() -> str:
    stream = Stream(SEED, "synthetic debris")
    jd, fraction = julian_date(EPOCH)
    lines: list[str] = []
    for index in range(COUNT):
        sat = Satrec()
        sat.sgp4init(
            WGS72,
            "i",
            FIRST_NUMBER + index,
            jd + fraction - SGP4_EPOCH_JD,
            0.0,
            0.0,
            0.0,
            stream.uniform(0.0, MAX_ECCENTRICITY),
            math.radians(stream.uniform(0.0, 360.0)),
            math.radians(stream.uniform(*INCLINATION_DEG)),
            math.radians(stream.uniform(0.0, 360.0)),
            mean_motion_rad_per_min(stream.uniform(*ALTITUDE_KM)),
            math.radians(stream.uniform(0.0, 360.0)),
        )
        sat.classification = "U"
        sat.intldesg = "27900A"
        line1, line2 = export_tle(sat)
        lines += [f"SYNTHETIC DEBRIS {index + 1:03d}", line1, line2]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    OUT.write_text(sample_text(), encoding="ascii")
    print(f"wrote {OUT.name}: {COUNT} made-up objects, seed {SEED}")
