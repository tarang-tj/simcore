"""The satellites of a study: a Walker pattern built for this run, or a TLE file read and age-checked."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sgp4.api import Satrec
from simcore.engine import Simulation
from simcore.errors import ModelError

from .frames import julian_date
from .schema import TleInputs, WalkerInputs
from .tle import epoch_of, parse_tle_text, satrec_from_tle
from .walker import satrec_from_orbit, walker


@dataclass(frozen=True)
class Fleet:
    sats: tuple[Satrec, ...]
    names: tuple[str, ...]
    planes: tuple[int, ...]  # 1 for the first Walker plane; 0 for a satellite read from a TLE file


def element_key(sat: Satrec) -> tuple[float, ...]:
    """What makes two element sets the same object at the same date: number, epoch and the six elements."""
    return (
        sat.satnum,
        sat.jdsatepoch,
        sat.jdsatepochF,
        sat.no_kozai,
        sat.ecco,
        sat.inclo,
        sat.nodeo,
        sat.argpo,
        sat.mo,
    )


def tle_fleet(
    file: str, max_age_days: float, files: Mapping[str, Path], start: datetime, duration_seconds: float, what: str
) -> Fleet:
    """Read a TLE file named under input_files, refusing elements too old for the window."""
    path = files.get(file)
    if path is None:
        raise ModelError(f"{what} names the file '{file}', which is not listed under input_files")
    try:
        text = path.read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError) as exc:
        raise ModelError(f"the TLE file '{file}' could not be read as plain text ({exc})") from None
    sets = parse_tle_text(text, source=path.name)
    sats = [satrec_from_tle(tle) for tle in sets]
    seen: dict[tuple[float, ...], str] = {}
    for tle, sat in zip(sets, sats, strict=True):
        key = element_key(sat)
        if key in seen:
            raise ModelError(
                f"the TLE file '{file}' lists the same element set twice ({seen[key]} and {tle.name}); remove one, "
                "or the two copies would be reported as objects 0 km apart"
            )
        seen[key] = tle.name
    end = start + timedelta(seconds=duration_seconds)
    for tle, sat in zip(sets, sats, strict=True):
        epoch = epoch_of(sat)
        age_days = max(abs((start - epoch).total_seconds()), abs((end - epoch).total_seconds())) / 86400.0
        if age_days > max_age_days:
            raise ModelError(
                f"{tle.name}: its elements are dated {epoch:%Y-%m-%d} and the window reaches {age_days:,.0f} days "
                f"from that date; SGP4 positions are not trustworthy that far out "
                f"(max_element_age_days is {max_age_days:g})"
            )
    return Fleet(tuple(sats), tuple(tle.name for tle in sets), (0,) * len(sats))


def walker_fleet(spec: WalkerInputs, start: datetime, raan_offset_deg: float, anomaly_offset_deg: float) -> Fleet:
    jd, fraction = julian_date(start)
    orbits = walker(
        planes=spec.planes,
        sats_per_plane=spec.sats_per_plane,
        altitude_km=spec.altitude_km,
        inclination_deg=spec.inclination_deg,
        phasing=spec.phasing,
        raan_spread_deg=spec.raan_spread_deg,
        raan_offset_deg=raan_offset_deg,
        anomaly_offset_deg=anomaly_offset_deg,
    )
    sats = tuple(satrec_from_orbit(orbit, jd + fraction, number) for number, orbit in enumerate(orbits, start=1))
    planes = tuple(index // spec.sats_per_plane + 1 for index in range(len(orbits)))
    return Fleet(sats, tuple(orbit.name for orbit in orbits), planes)


def fleet_for_check(
    spec: WalkerInputs | TleInputs, files: Mapping[str, Path], start: datetime, duration_seconds: float
) -> Fleet:
    """The fleet with no random turn: the same satellites a run would get, for checks made before run 0."""
    if isinstance(spec, WalkerInputs):
        return walker_fleet(spec, start, 0.0, 0.0)
    return tle_fleet(spec.file, spec.max_element_age_days, files, start, duration_seconds, "the constellation")


def fleet_for_run(sim: Simulation, spec: WalkerInputs | TleInputs, files: Mapping[str, Path]) -> Fleet:
    if isinstance(spec, WalkerInputs):
        turn = sim.stream("constellation_start")
        raan_offset = turn.uniform(0.0, 360.0) if spec.unknown_start else 0.0
        anomaly_offset = turn.uniform(0.0, 360.0) if spec.unknown_start else 0.0
        return walker_fleet(spec, sim.start, raan_offset, anomaly_offset)
    return tle_fleet(spec.file, spec.max_element_age_days, files, sim.start, sim.duration_seconds, "the constellation")
