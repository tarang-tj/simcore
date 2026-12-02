"""The model the core runs: coverage of a grid and of ground stations by a constellation."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import timedelta
from pathlib import Path

import numpy as np
from sgp4.api import Satrec
from simcore.engine import Simulation
from simcore.errors import ModelError
from simcore.model import MetricSpec, Model, register

from .coverage import covered_times, gap_seconds, grid_points
from .frames import julian_date
from .propagate import positions_ecef
from .schema import CoverageInputs, TleInputs, WalkerInputs
from .tle import epoch_of, parse_tle_text, satrec_from_tle
from .walker import satrec_from_orbit, walker

MAX_SATELLITE_STEPS = 4_000_000  # satellites x time steps; about 100 MB of positions
MAX_GRID_POINTS = 5_000


def _metric(name: str, unit: str, better: str, description: str) -> MetricSpec:
    return MetricSpec.model_validate({"name": name, "unit": unit, "better": better, "description": description})


@register
class ConstellationCoverage(Model[CoverageInputs]):
    name = "orbital.constellation_coverage"
    summary = "Line-of-sight coverage of a grid and of ground stations by a Walker or TLE constellation."
    inputs_model = CoverageInputs
    metrics = (
        _metric("grid_coverage_fraction", "fraction", "higher", "Share of time a grid point has a satellite in view"),
        _metric("worst_point_coverage_fraction", "fraction", "higher", "The same share at the worst grid point"),
        _metric("longest_gap_minutes", "min", "lower", "Longest time any grid point went without a satellite in view"),
        _metric("mean_gap_minutes", "min", "lower", "Average length of a gap, over all grid points"),
        _metric("station_contact_minutes_per_day", "min/day", "higher", "Contact time per day, averaged over stations"),
        _metric("station_longest_wait_minutes", "min", "lower", "Longest time any station waited for a satellite"),
    )

    def run(self, sim: Simulation, inputs: CoverageInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
        step = inputs.step_seconds
        seconds = np.array([time for _, time in sim.steps(step)], dtype=np.float64)
        jd, fraction0 = julian_date(sim.start)
        sats, names = self._satellites(sim, inputs.constellation, files, jd + fraction0)
        if len(sats) * len(seconds) > MAX_SATELLITE_STEPS:
            raise ModelError(
                f"{len(sats)} satellites x {len(seconds):,} time steps is more than this model holds in memory "
                f"({MAX_SATELLITE_STEPS:,}); use a longer step_seconds or a shorter window"
            )
        grid = inputs.grid
        points = grid_points(
            grid.lat_min_deg, grid.lat_max_deg, grid.lon_min_deg, grid.lon_max_deg, grid.resolution_deg
        )
        if len(points) > MAX_GRID_POINTS:
            raise ModelError(
                f"the grid has {len(points):,} points; the limit is {MAX_GRID_POINTS:,}, so use a coarser one"
            )
        ecef = positions_ecef(sats, names, jd, fraction0 + seconds / 86400.0)

        shares: list[float] = []
        weights: list[float] = []  # a degree of longitude is narrower near the poles
        gaps: list[float] = []
        for lat, lon in points:
            covered = covered_times(ecef, lat, lon, 0.0, inputs.min_elevation_deg)
            shares.append(float(covered.mean()))
            weights.append(max(math.cos(math.radians(lat)), 1e-9))
            gaps.extend(gap_seconds(covered, step))

        contact_minutes: list[float] = []
        waits: list[float] = [0.0]
        for station in inputs.stations:
            covered = covered_times(ecef, station.lat_deg, station.lon_deg, station.alt_m, station.min_elevation_deg)
            contact_minutes.append(float(covered.sum()) * step / 60.0)
            waits.extend(gap_seconds(covered, step))

        days = sim.duration_seconds / 86400.0
        return {
            "grid_coverage_fraction": sum(s * w for s, w in zip(shares, weights, strict=True)) / sum(weights),
            "worst_point_coverage_fraction": min(shares),
            "longest_gap_minutes": max(gaps, default=0.0) / 60.0,
            "mean_gap_minutes": (sum(gaps) / len(gaps) / 60.0) if gaps else 0.0,
            "station_contact_minutes_per_day": sum(contact_minutes) / len(contact_minutes) / days,
            "station_longest_wait_minutes": max(waits) / 60.0,
        }

    def _satellites(
        self, sim: Simulation, spec: WalkerInputs | TleInputs, files: Mapping[str, Path], start_jd: float
    ) -> tuple[list[Satrec], list[str]]:
        if isinstance(spec, WalkerInputs):
            turn = sim.stream("constellation_start")
            raan_offset = turn.uniform(0.0, 360.0) if spec.unknown_start else 0.0
            anomaly_offset = turn.uniform(0.0, 360.0) if spec.unknown_start else 0.0
            orbits = walker(
                planes=spec.planes,
                sats_per_plane=spec.sats_per_plane,
                altitude_km=spec.altitude_km,
                inclination_deg=spec.inclination_deg,
                phasing=spec.phasing,
                raan_spread_deg=spec.raan_spread_deg,
                raan_offset_deg=raan_offset,
                anomaly_offset_deg=anomaly_offset,
            )
            sats = [satrec_from_orbit(orbit, start_jd, number) for number, orbit in enumerate(orbits, start=1)]
            return sats, [orbit.name for orbit in orbits]

        path = files.get(spec.file)
        if path is None:
            raise ModelError(f"the constellation names the file '{spec.file}', which is not listed under input_files")
        try:
            text = path.read_text(encoding="ascii")
        except (OSError, UnicodeDecodeError) as exc:
            raise ModelError(f"the TLE file '{spec.file}' could not be read as plain text ({exc})") from None
        sets = parse_tle_text(text, source=path.name)
        sats = [satrec_from_tle(tle) for tle in sets]
        end = sim.start + timedelta(seconds=sim.duration_seconds)
        for tle, sat in zip(sets, sats, strict=True):
            epoch = epoch_of(sat)
            age_days = max(abs((sim.start - epoch).total_seconds()), abs((end - epoch).total_seconds())) / 86400.0
            if age_days > spec.max_element_age_days:
                raise ModelError(
                    f"{tle.name}: its elements are dated {epoch:%Y-%m-%d} and the window reaches {age_days:,.0f} days "
                    f"from that date; SGP4 positions are not trustworthy that far out "
                    f"(max_element_age_days is {spec.max_element_age_days:g})"
                )
        return sats, [tle.name for tle in sets]
