"""The validation cases from PLAN.md section 5: is the orbital model right, checked against things
that do not come from this code (a published reference set, textbook formulas, published constants)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from simorbital.coverage import covered_times, gap_seconds
from simorbital.frames import elevation_deg, gmst_rad, julian_date, site_ecef, teme_to_ecef
from simorbital.passes import find_passes
from simorbital.propagate import positions_ecef, positions_teme
from simorbital.tle import parse_tle_text, satrec_from_tle
from simorbital.walker import EARTH_RADIUS_KM, CircularOrbit, mean_motion_rad_per_min, satrec_from_orbit, walker

from .conftest import SGP4_DIR, verification_tle

START = datetime(2027, 3, 1, tzinfo=UTC)
J2 = 1.082616e-3  # WGS-72
EARTH_TURN_RAD_S = 2.0 * math.pi * 1.00273790935 / 86400.0  # one turn per sidereal day


def reference_positions() -> dict[str, np.ndarray]:
    """tcppver.out: for each object, rows of (minutes from epoch, x, y, z, ...) in km, TEME."""
    table: dict[str, list[list[float]]] = {}
    current = ""
    for line in (SGP4_DIR / "tcppver.out").read_text(encoding="ascii").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == "xx":
            current = parts[0]
            table[current] = []
        elif current and len(parts) >= 7:
            table[current].append([float(value) for value in parts[:4]])
    return {name: np.array(rows) for name, rows in table.items()}


# 1. SGP4 against the published verification set -----------------------------------

CASES = [
    ("28057", "CBERS 2: low orbit, nearly circular"),
    ("06251", "DELTA 1 debris: low orbit with moderate drag"),
    ("08195", "MOLNIYA 2-14: 12-hour orbit, eccentricity near 0.7"),
    ("28129", "NAVSTAR 53: 12-hour GPS orbit (deep space)"),
    ("24208", "ITALSAT 2: 24-hour geostationary orbit (deep space)"),
]


@pytest.mark.parametrize(("number", "label"), CASES, ids=[label.split(":")[0] for _, label in CASES])
def test_positions_match_the_published_sgp4_verification_set(number: str, label: str) -> None:
    """Vallado et al., "Revisiting Spacetrack Report #3": the reference output is printed to 8 decimals
    of a kilometre, so agreement to a hundredth of a millimetre is agreement to the last printed digit.
    Measured on 2026-12-02: the largest error over all five cases was 7.4e-9 km."""
    line1, line2 = verification_tle(number)
    sat = satrec_from_tle(parse_tle_text(f"{line1}\n{line2}")[0])
    rows = reference_positions()[str(int(number))]
    assert len(rows) >= 13 and rows[-1, 0] >= 1440.0  # at least a day of reference points
    ours = positions_teme(sat, sat.jdsatepoch, sat.jdsatepochF + rows[:, 0] / 1440.0)
    assert float(np.linalg.norm(ours - rows[:, 1:4], axis=1).max()) < 1e-8


# Frames against published constants --------------------------------------------------


def test_sidereal_angle_at_j2000_is_the_published_value() -> None:
    """GMST at 2000 January 1, 12:00 UT1 is 18h 41m 50.54841s = 280.46061837 degrees (IAU 1982)."""
    assert julian_date(datetime(2000, 1, 1, 12, tzinfo=UTC)) == (2451544.5, 0.5)
    angle = math.degrees(float(gmst_rad(2451544.5, np.array([0.5]))[0]))
    assert angle == pytest.approx(280.46061837, abs=1e-8)
    day_later = math.degrees(float(gmst_rad(2451545.5, np.array([0.5]))[0]))
    assert (day_later - angle) % 360.0 == pytest.approx(0.98564736, abs=1e-6)  # the Earth's extra turn per day
    with pytest.raises(ValueError, match="time zone"):
        julian_date(datetime(2000, 1, 1, 12))


def test_ground_points_sit_on_the_wgs84_ellipsoid() -> None:
    equator, up = site_ecef(0.0, 0.0)
    assert equator.tolist() == pytest.approx([6378.137, 0.0, 0.0], abs=1e-9) and up.tolist() == [1.0, 0.0, 0.0]
    pole, _ = site_ecef(90.0, 0.0)
    assert pole.tolist() == pytest.approx([0.0, 0.0, 6356.752314245], abs=1e-6)  # the published polar radius
    west, _ = site_ecef(0.0, -90.0, alt_m=1000.0)
    assert west.tolist() == pytest.approx([0.0, -6379.137, 0.0], abs=1e-9)


def test_elevation_and_the_turn_into_the_earth_fixed_frame() -> None:
    site, up = site_ecef(0.0, 0.0)
    overhead = np.array([[7000.0, 0.0, 0.0]])
    assert float(elevation_deg(overhead, site, up)[0]) == pytest.approx(90.0)
    on_horizon = np.array([[6378.137, 500.0, 0.0]])
    assert float(elevation_deg(on_horizon, site, up)[0]) == pytest.approx(0.0, abs=1e-9)
    assert float(elevation_deg(-overhead, site, up)[0]) == pytest.approx(-90.0)
    # after a quarter turn of the Earth, a point fixed in space on the x axis lies over longitude 90 west
    turned = teme_to_ecef(np.array([[7000.0, 0.0, 0.0]]), np.array([math.pi / 2]))
    assert turned[0].tolist() == pytest.approx([0.0, -7000.0, 0.0], abs=1e-9)


# 2. One satellite, one station, one pass, by hand ----------------------------------


def equatorial_satellite():  # type: ignore[no-untyped-def]
    jd, fraction = julian_date(START)
    return satrec_from_orbit(CircularOrbit("eq", 550.0, 0.0, 0.0, 0.0), jd + fraction)


def hand_pass(radius_km: float, mask_deg: float) -> tuple[float, float]:
    """(pass length, time between passes) in seconds for a circular equatorial orbit over an equator station.

    Geometry: the satellite is above the mask while it is within an Earth-central angle
    lam = acos(Re * cos(mask) / r) - mask of the station.
    Rates: the satellite's longitude advances at n * (1 + 1.5 * J2 * (Re / a)^2) for an equatorial orbit
    (mean motion plus the oblateness drift of perigee and node); the station turns with the Earth.
    """
    mask = math.radians(mask_deg)
    lam = math.acos(6378.137 * math.cos(mask) / radius_km) - mask
    a = EARTH_RADIUS_KM + 550.0
    rate = mean_motion_rad_per_min(550.0) / 60.0 * (1.0 + 1.5 * J2 * (EARTH_RADIUS_KM / a) ** 2) - EARTH_TURN_RAD_S
    return 2.0 * lam / rate, 2.0 * math.pi / rate


def test_a_pass_matches_a_hand_calculation() -> None:
    sat = equatorial_satellite()
    passes = find_passes(sat, START, 86400.0, lat_deg=0.0, lon_deg=-100.0, min_elevation_deg=10.0)
    whole = [p for p in passes if not p.cut_by_window]
    assert len(whole) == len(passes) == 14

    jd, fraction = julian_date(START)
    radius = float(np.linalg.norm(positions_teme(sat, jd, fraction + np.arange(0, 6000, 10) / 86400.0), axis=1).mean())
    assert radius == pytest.approx(EARTH_RADIUS_KM + 550.0, abs=5.0)  # SGP4 puts the orbit a few km off the request
    assert radius < EARTH_RADIUS_KM + 550.0 - 2.0  # ... and below it; README states this

    length, spacing = hand_pass(radius, 10.0)
    for one in whole:
        assert one.duration_seconds == pytest.approx(length, abs=0.05)  # hand: 508.22 s
        assert one.peak_elevation_deg == pytest.approx(90.0, abs=0.01)  # it goes straight overhead
        assert one.peak_seconds == pytest.approx((one.rise_seconds + one.set_seconds) / 2.0, abs=0.01)
    gaps = [b.rise_seconds - a.rise_seconds for a, b in zip(whole, whole[1:], strict=False)]
    assert gaps == pytest.approx([spacing] * 13, abs=0.1)  # hand: 6,139.46 s

    # with the altitude as requested (no knowledge of what SGP4 did) the hand figure is within 2 s
    assert whole[0].duration_seconds == pytest.approx(hand_pass(EARTH_RADIUS_KM + 550.0, 10.0)[0], abs=2.5)
    # a higher mask gives a shorter pass, by the same formula
    steep = find_passes(sat, START, 20000.0, lat_deg=0.0, lon_deg=-100.0, min_elevation_deg=40.0)
    assert steep[0].duration_seconds == pytest.approx(hand_pass(radius, 40.0)[0], abs=0.05)


def test_a_pass_under_way_at_a_window_edge_is_marked() -> None:
    sat = equatorial_satellite()
    first = find_passes(sat, START, 86400.0, lat_deg=0.0, lon_deg=-100.0, min_elevation_deg=10.0)[0]
    inside = START + timedelta(seconds=first.rise_seconds + 200.0)
    cut = find_passes(sat, inside, 100.0, lat_deg=0.0, lon_deg=-100.0, min_elevation_deg=10.0)
    assert len(cut) == 1 and cut[0].cut_by_window
    assert (cut[0].rise_seconds, cut[0].set_seconds) == (0.0, 100.0)
    later = find_passes(sat, inside, 2000.0, lat_deg=0.0, lon_deg=-100.0, min_elevation_deg=10.0)[0]
    assert later.cut_by_window and later.rise_seconds == 0.0
    assert later.set_seconds == pytest.approx(first.duration_seconds - 200.0, abs=0.01)
    assert find_passes(sat, START, 86400.0, lat_deg=80.0, lon_deg=0.0) == []  # never seen from the far north


def test_sampled_coverage_matches_the_pass_arithmetic() -> None:
    """Over ten laps relative to the ground, the share of time in view is pass length / time between passes."""
    sat = equatorial_satellite()
    radius_pass, spacing = 508.22, 6139.42
    step = 5.0
    jd, fraction = julian_date(START)
    seconds = np.arange(0.0, 10 * spacing, step)
    ecef = positions_ecef([sat], ["eq"], jd, fraction + seconds / 86400.0)
    covered = covered_times(ecef, 0.0, -100.0, 0.0, 10.0)
    assert float(covered.mean()) == pytest.approx(radius_pass / spacing, abs=step / spacing)
    gaps = gap_seconds(covered, step)
    assert len(gaps) == 11 and gaps[1:-1] == pytest.approx([spacing - radius_pass] * 9, abs=2 * step)
    assert not covered_times(ecef, 80.0, -100.0, 0.0, 10.0).any()
    assert gap_seconds(np.array([True, False, False, True, False]), 30.0) == [60.0, 30.0]
    assert gap_seconds(np.array([True, True]), 30.0) == []


# 3. Walker counts and geometry, measured from where SGP4 puts the satellites ----------


def plane_and_position(sat, jd: float) -> tuple[float, float, float]:  # type: ignore[no-untyped-def]
    """(inclination, node longitude, angle from the node) in degrees, from two positions a minute apart."""
    now, soon = positions_teme(sat, jd, np.array([0.0, 60.0 / 86400.0]))
    normal = np.cross(now, soon)
    normal /= np.linalg.norm(normal)
    node = np.array([-normal[1], normal[0], 0.0])
    node /= np.linalg.norm(node)
    along = math.degrees(math.atan2(float(np.cross(node, now) @ normal), float(node @ now)))
    return math.degrees(math.acos(normal[2])), math.degrees(math.atan2(node[1], node[0])) % 360.0, along % 360.0


def angle_between(a: float, b: float) -> float:
    return (a - b + 180.0) % 360.0 - 180.0


@pytest.mark.parametrize(
    ("planes", "per_plane", "phasing", "spread"), [(4, 6, 1, 360.0), (3, 5, 2, 360.0), (6, 2, 0, 180.0)]
)
def test_a_walker_constellation_has_the_geometry_of_the_formula(
    planes: int, per_plane: int, phasing: int, spread: float
) -> None:
    orbits = walker(
        planes=planes,
        sats_per_plane=per_plane,
        altitude_km=550.0,
        inclination_deg=53.0,
        phasing=phasing,
        raan_spread_deg=spread,
    )
    total = planes * per_plane
    assert len(orbits) == total and len({orbit.name for orbit in orbits}) == total
    jd, fraction = julian_date(START)
    measured = [plane_and_position(satrec_from_orbit(orbit, jd + fraction), jd + fraction) for orbit in orbits]
    first_node, first_along = measured[0][1], measured[0][2]
    for index, (inclination, node, along) in enumerate(measured):
        plane, slot = divmod(index, per_plane)
        assert inclination == pytest.approx(53.0, abs=0.1)
        assert angle_between(node, first_node + plane * spread / planes) == pytest.approx(0.0, abs=0.05)
        expected = first_along + slot * 360.0 / per_plane + plane * phasing * 360.0 / total
        # 0.3 degrees: the J3 term in SGP4 gives a "circular" orbit an eccentricity near 0.001, which moves
        # a satellite up to about 0.2 degrees along its orbit. A wrong phasing formula is off by whole slots.
        assert angle_between(along, expected) == pytest.approx(0.0, abs=0.3)
        assert 360.0 / total > 3.0  # so a one-slot error could not hide inside the tolerance


def test_walker_offsets_turn_the_whole_constellation() -> None:
    plain = walker(planes=2, sats_per_plane=2, altitude_km=550.0, inclination_deg=53.0, phasing=1)
    turned = walker(
        planes=2,
        sats_per_plane=2,
        altitude_km=550.0,
        inclination_deg=53.0,
        phasing=1,
        raan_offset_deg=350.0,
        anomaly_offset_deg=20.0,
    )
    assert [(o.raan_deg, o.anomaly_deg) for o in plain] == [(0.0, 0.0), (0.0, 180.0), (180.0, 90.0), (180.0, 270.0)]
    assert [(o.raan_deg, o.anomaly_deg) for o in turned] == [
        (350.0, 20.0),
        (350.0, 200.0),
        (170.0, 110.0),
        (170.0, 290.0),
    ]
    with pytest.raises(ValueError, match="phasing"):
        walker(planes=2, sats_per_plane=2, altitude_km=550.0, inclination_deg=53.0, phasing=2)
    with pytest.raises(ValueError, match="at least one"):
        walker(planes=0, sats_per_plane=2, altitude_km=550.0, inclination_deg=53.0, phasing=0)


def test_an_orbit_that_has_come_down_stops_with_a_plain_message() -> None:
    """Two verification cases that decay. SGP4 flags some moments and not others, so positions are checked too."""
    from simorbital.errors import PropagationError

    def at(number: str, minutes: float) -> np.ndarray:
        line1, line2 = verification_tle(number)
        sat = satrec_from_tle(parse_tle_text(f"R/B\n{line1}\n{line2}")[0])
        return positions_teme(sat, sat.jdsatepoch, sat.jdsatepochF + np.array([0.0, minutes]) / 1440.0, "R/B")

    assert at("28872", 5.0).shape == (2, 3)  # still up five minutes after its epoch
    with pytest.raises(PropagationError, match="R/B: the orbit has decayed 60 minutes from its element epoch"):
        at("28872", 60.0)  # SGP4 says so itself
    with pytest.raises(PropagationError, match="R/B: is 14 km above the surface, so it has re-entered 50 minutes"):
        at("28872", 50.0)  # SGP4 reports no error here
    with pytest.raises(PropagationError, match="R/B: has no physical position 5,000 minutes"):
        at("29141", 5000.0)  # SGP4 reports no error and a position 120 million km away
