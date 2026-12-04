"""The extras of the three-dimensional picture: the sun, the cone under a satellite, who a station sees."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta, timezone

import numpy as np
import pytest

from simorbital.scene import footprint_deg, left_out, subsolar, visible_from
from simorbital.schema import LaunchDelayInputs, OutageInputs, RiskInputs


def test_the_sun_is_over_the_equator_at_an_equinox_and_the_tropics_at_a_solstice() -> None:
    # the instants are the published ones for 2027, to the minute
    assert subsolar(datetime(2027, 3, 20, 20, 25, tzinfo=UTC))[0] == pytest.approx(0.0, abs=0.02)
    assert subsolar(datetime(2027, 9, 23, 6, 2, tzinfo=UTC))[0] == pytest.approx(0.0, abs=0.02)
    assert subsolar(datetime(2027, 6, 21, 14, 11, tzinfo=UTC))[0] == pytest.approx(23.44, abs=0.02)
    assert subsolar(datetime(2027, 12, 22, 2, 42, tzinfo=UTC))[0] == pytest.approx(-23.44, abs=0.02)


def test_at_noon_utc_the_sun_is_over_greenwich_give_or_take_the_equation_of_time() -> None:
    # The sun runs up to 16.5 minutes ahead of or behind the clock, which is 4.1 degrees of longitude.
    noons = [datetime(2027, 1, 1, 12, tzinfo=UTC) + timedelta(days=day) for day in range(365)]
    longitudes = [subsolar(noon)[1] for noon in noons]
    assert max(abs(lon) for lon in longitudes) < 4.2
    # Published equation of time: 16.4 minutes fast on 3 November (the sun is already west of Greenwich at
    # noon), 14.2 minutes slow on 11 February, and nothing on 15 April. A minute of time is a quarter of a degree.
    assert subsolar(datetime(2027, 11, 3, 12, tzinfo=UTC))[1] == pytest.approx(-16.4 / 4.0, abs=0.05)
    assert subsolar(datetime(2027, 2, 11, 12, tzinfo=UTC))[1] == pytest.approx(14.2 / 4.0, abs=0.05)
    assert subsolar(datetime(2027, 4, 15, 12, tzinfo=UTC))[1] == pytest.approx(0.0, abs=0.1)


def test_the_sun_goes_west_fifteen_degrees_an_hour_and_the_zone_of_the_time_does_not_matter() -> None:
    assert subsolar(datetime(2027, 4, 15, 18, tzinfo=UTC))[1] == pytest.approx(-90.0, abs=0.1)
    assert subsolar(datetime(2027, 4, 15, 6, tzinfo=UTC))[1] == pytest.approx(90.0, abs=0.1)
    assert abs(subsolar(datetime(2027, 4, 15, 0, tzinfo=UTC))[1]) == pytest.approx(180.0, abs=0.1)
    west = datetime(2027, 4, 15, 10, tzinfo=timezone(timedelta(hours=-8)))
    assert subsolar(west) == subsolar(datetime(2027, 4, 15, 18, tzinfo=UTC))


def test_the_ground_circle_under_a_satellite() -> None:
    assert footprint_deg(0.0, 2.0) == pytest.approx(60.0)  # the horizon from two radii out: acos(1/2)
    assert footprint_deg(25.0, 1.0862) == pytest.approx(8.45, abs=0.01)  # 550 km up, a 25 degree mask
    assert footprint_deg(25.0, 1.0862) < footprint_deg(10.0, 1.0862) < footprint_deg(10.0, 1.2)
    # the edge of the circle is where the elevation equals the mask: check it from the triangle itself
    reach, height = math.radians(footprint_deg(25.0, 1.0862)), 1.0862
    elevation = math.atan2(height * math.cos(reach) - 1.0, height * math.sin(reach))
    assert math.degrees(elevation) == pytest.approx(25.0, abs=1e-6)


def test_a_station_sees_what_is_overhead_and_exists_and_nothing_while_it_is_out() -> None:
    overhead, far = [7000.0, 0.0, 0.0], [-7000.0, 0.0, 0.0]  # km: above 0N 0E, and above the far side
    ecef = np.array([[overhead] * 3, [far] * 3, [overhead] * 3])  # three satellites, three times
    present = np.array([[True, True, True], [True, True, True], [False, True, True]])
    out = np.array([False, False, True])
    assert visible_from(ecef, 0.0, 0.0, 0.0, 10.0, present, out) == [[0], [0, 2], []]


def test_the_sun_refuses_a_time_with_no_zone() -> None:
    # read as local time it would put the sun over the wrong meridian, differently on every machine
    with pytest.raises(ValueError, match="needs a time zone"):
        subsolar(datetime(2027, 4, 15, 18))  # noqa: DTZ001


def test_what_happens_after_the_time_shown_is_said_in_words() -> None:
    day = 86400.0
    assert left_out(RiskInputs(), day) == []
    late = RiskInputs(launch_delay=LaunchDelayInputs(plane=2, days=30.0))
    assert left_out(late, day) == [
        "plane 2 is launched 30 days late, after the time shown, so its satellites are absent from the whole picture"
    ]
    # a plane that arrives during the time shown is in the picture, so nothing is said; the boundary counts as after
    assert left_out(RiskInputs(launch_delay=LaunchDelayInputs(plane=2, days=0.5)), day) == []
    assert len(left_out(RiskInputs(launch_delay=LaunchDelayInputs(plane=2, days=1.0)), day)) == 1
    outages = RiskInputs(
        station_outages=[
            OutageInputs(station="North", start_hours=6.0, hours=12.0),  # on the day strip
            OutageInputs(station="South", start_hours=30.0, hours=4.5),  # the second day
        ]
    )
    assert left_out(outages, day) == ["South is out of service for 4.5 hours from hour 30, after the time shown"]
    assert left_out(outages, 3600.0 * 6) == [
        "North is out of service for 12 hours from hour 6, after the time shown",
        "South is out of service for 4.5 hours from hour 30, after the time shown",
    ]
