"""The model the core runs: coverage of a grid and of ground stations by a constellation, with risk cases."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import numpy as np
from simcore.engine import Simulation
from simcore.errors import ModelError
from simcore.model import MetricSpec, Model, register

from .constellation import fleet_for_check, fleet_for_run
from .coverage import covered_times, gaps_in_blocks, grid_points, in_view
from .details import element_age_table, grid_table, in_view_table, pass_table, risk_table
from .frames import julian_date
from .propagate import positions_ecef, positions_teme
from .risk import availability, check_failures, failed_count, in_outage, pick_failed, sampled_days
from .schema import CoverageInputs

MAX_SATELLITE_STEPS = 4_000_000  # satellites x time steps; about 100 MB of positions
MAX_GRID_POINTS = 5_000


def metric(name: str, unit: str, better: str, description: str) -> MetricSpec:
    return MetricSpec.model_validate({"name": name, "unit": unit, "better": better, "description": description})


def refuse_if_too_large(satellites: int, steps: int) -> None:
    if satellites * steps > MAX_SATELLITE_STEPS:
        raise ModelError(
            f"{satellites} satellites x {steps:,} time steps is more than this model holds in memory "
            f"({MAX_SATELLITE_STEPS:,}); use a longer step_seconds, a shorter window or sample_every_days"
        )


@register
class ConstellationCoverage(Model[CoverageInputs]):
    name = "orbital.constellation_coverage"
    summary = "Line-of-sight coverage of a grid and of ground stations, with failures, a late plane and outages."
    inputs_model = CoverageInputs
    metrics = (
        metric("grid_coverage_fraction", "fraction", "higher", "Share of time a grid point has a satellite in view"),
        metric("worst_point_coverage_fraction", "fraction", "higher", "The same share at the worst grid point"),
        metric("longest_gap_minutes", "min", "lower", "Longest time any grid point went without a satellite in view"),
        metric("mean_gap_minutes", "min", "lower", "Average length of a gap, over all grid points"),
        metric("station_contact_minutes_per_day", "min/day", "higher", "Contact time per day, averaged over stations"),
        metric("station_longest_wait_minutes", "min", "lower", "Longest time any station waited for a satellite"),
        metric("satellites_failed", "satellites", "lower", "Satellites dead for the whole window in this run"),
    )

    def check(
        self, start: datetime, duration_seconds: float, inputs: CoverageInputs, files: Mapping[str, Path]
    ) -> None:
        fleet = fleet_for_check(inputs.constellation, files, start, duration_seconds)
        check_failures(inputs.risk.failure_fraction, len(fleet.sats))
        for outage in inputs.risk.station_outages:
            if outage.start_hours * 3600.0 >= duration_seconds:
                raise ModelError(
                    f"the outage of {outage.station} starts {outage.start_hours:g} hours in, after the window "
                    "has ended, so it would change nothing"
                )
        clock = Simulation(start=start, duration_seconds=duration_seconds, seed=0)
        every = np.array([time for _, time in clock.steps(inputs.step_seconds)], dtype=np.float64)
        seconds = sampled_days(every, inputs.sample_every_days)[0]
        survivors = len(fleet.sats) - failed_count(inputs.risk.failure_fraction, len(fleet.sats))
        refuse_if_too_large(survivors, len(seconds))
        self._points(inputs)
        jd, fraction0 = julian_date(start)
        for sat, name in zip(
            fleet.sats, fleet.names, strict=True
        ):  # an object that comes down in the window stops here
            positions_teme(sat, jd, fraction0 + seconds / 86400.0, name)

    def _points(self, inputs: CoverageInputs) -> list[tuple[float, float]]:
        grid = inputs.grid
        points = grid_points(
            grid.lat_min_deg, grid.lat_max_deg, grid.lon_min_deg, grid.lon_max_deg, grid.resolution_deg
        )
        if len(points) > MAX_GRID_POINTS:
            raise ModelError(
                f"the grid has {len(points):,} points; the limit is {MAX_GRID_POINTS:,}, so use a coarser one"
            )
        return points

    def run(self, sim: Simulation, inputs: CoverageInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
        step = inputs.step_seconds
        risk = inputs.risk
        every = np.array([time for _, time in sim.steps(step)], dtype=np.float64)
        seconds, ends = sampled_days(every, inputs.sample_every_days)
        fleet = fleet_for_run(sim, inputs.constellation, files)
        check_failures(risk.failure_fraction, len(fleet.sats))
        failed = pick_failed(sim.stream("failures"), risk.failure_fraction, len(fleet.sats))
        dead = set(failed)
        working = [index for index in range(len(fleet.sats)) if index not in dead]
        sats = [fleet.sats[index] for index in working]
        names = [fleet.names[index] for index in working]
        planes = [fleet.planes[index] for index in working]
        refuse_if_too_large(len(sats), len(seconds))
        points = self._points(inputs)

        jd, fraction0 = julian_date(sim.start)
        ecef = positions_ecef(sats, names, jd, fraction0 + seconds / 86400.0)
        delay = risk.launch_delay
        available = None if delay is None else availability(planes, delay.plane, delay.days, seconds)

        shares: list[float] = []
        weights: list[float] = []  # a degree of longitude is narrower near the poles
        gaps: list[float] = []
        longest: list[float] = []
        for lat, lon in points:
            covered = covered_times(ecef, lat, lon, 0.0, inputs.min_elevation_deg, available)
            shares.append(float(covered.mean()))
            weights.append(max(math.cos(math.radians(lat)), 1e-9))
            here = gaps_in_blocks(covered, ends, step)
            gaps.extend(here)
            longest.append(max(here, default=0.0))

        contact_minutes: list[float] = []
        waits: list[float] = [0.0]
        counts = []
        for station in inputs.stations:
            count = in_view(ecef, station.lat_deg, station.lon_deg, station.alt_m, station.min_elevation_deg, available)
            count[in_outage(risk.station_outages, station.name, seconds)] = 0
            counts.append(count)
            contact_minutes.append(float((count > 0).sum()) * step / 60.0)
            waits.extend(gaps_in_blocks(count > 0, ends, step))

        if sim.keep_tables:
            first = inputs.stations[0]
            if failed or delay is not None or risk.station_outages:
                sim.table(*risk_table([fleet.names[index] for index in failed], risk))
            if any(plane == 0 for plane in fleet.planes):  # read from a TLE file: show how old each set is
                sim.table(*element_age_table(fleet.sats, fleet.names, sim))
            sim.table(*grid_table(points, shares, longest))
            sim.table(*in_view_table(first.name, counts[0], seconds))
            late = {delay.plane: delay.days * 86400.0} if delay is not None else {}
            sim.table(*pass_table(first, sats, names, [late.get(plane, 0.0) for plane in planes], sim))

        days = len(seconds) * step / 86400.0  # simulated time: the whole window unless days are sampled
        return {
            "grid_coverage_fraction": sum(s * w for s, w in zip(shares, weights, strict=True)) / sum(weights),
            "worst_point_coverage_fraction": min(shares),
            "longest_gap_minutes": max(gaps, default=0.0) / 60.0,
            "mean_gap_minutes": (sum(gaps) / len(gaps) / 60.0) if gaps else 0.0,
            "station_contact_minutes_per_day": sum(contact_minutes) / len(contact_minutes) / days,
            "station_longest_wait_minutes": max(waits) / 60.0,
            "satellites_failed": float(len(failed)),
        }
