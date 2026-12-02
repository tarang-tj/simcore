"""The close-approach model: how near the constellation's satellites come to each other and to a catalog sample."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import numpy as np
from simcore.engine import Simulation
from simcore.errors import ModelError
from simcore.model import Model, register

from .constellation import Fleet, element_key, fleet_for_check, fleet_for_run, tle_fleet
from .details import element_age_table, short
from .frames import julian_date
from .model import metric, refuse_if_too_large
from .propagate import positions_teme
from .schema import ApproachInputs, TleInputs
from .screen import closest_approaches

MAX_ROWS_SHOWN = 25


def _catalog(inputs: ApproachInputs, files: Mapping[str, Path], start: datetime, duration_seconds: float) -> Fleet:
    """The objects to screen against. An exact copy of a constellation member's element set is left out."""
    if inputs.catalog is None:
        return Fleet((), (), ())
    fleet = tle_fleet(
        inputs.catalog.file, inputs.catalog.max_element_age_days, files, start, duration_seconds, "the catalog"
    )
    if not isinstance(inputs.constellation, TleInputs):
        return fleet
    # only an exact copy of a member's element set is left out; a different object with the same number is kept
    members = fleet_for_check(inputs.constellation, files, start, duration_seconds)
    own = {element_key(sat) for sat in members.sats}
    kept = [index for index, sat in enumerate(fleet.sats) if element_key(sat) not in own]
    return Fleet(tuple(fleet.sats[i] for i in kept), tuple(fleet.names[i] for i in kept), (0,) * len(kept))


def _refuse_if_no_pairs(members: int, others: int, member_pairs: bool) -> None:
    if others == 0 and (members < 2 or not member_pairs):
        raise ModelError(
            "there is no pair of objects to screen: the constellation needs two satellites, "
            "or the catalog needs an object that is not already a member"
        )


@register
class CloseApproach(Model[ApproachInputs]):
    name = "orbital.close_approach"
    summary = (
        "Closest distances between a constellation's satellites and a catalog sample. Not a collision probability."
    )
    inputs_model = ApproachInputs
    metrics = (
        metric(
            "closest_approach_km",
            "km",
            "higher",
            "Smallest distance between any screened pair, from SGP4 positions. Not a miss distance to act on",
        ),
        metric("pairs_under_threshold", "pairs", "lower", "Pairs of objects that came nearer than threshold_km"),
        metric(
            "approaches_under_threshold",
            "passes",
            "lower",
            "Separate close passes nearer than threshold_km (a pair that stays close is counted at each closest point)",
        ),
    )

    def check(
        self, start: datetime, duration_seconds: float, inputs: ApproachInputs, files: Mapping[str, Path]
    ) -> None:
        members = fleet_for_check(inputs.constellation, files, start, duration_seconds)
        others = _catalog(inputs, files, start, duration_seconds)
        _refuse_if_no_pairs(len(members.sats), len(others.sats), inputs.member_pairs)
        clock = Simulation(start=start, duration_seconds=duration_seconds, seed=0)
        steps = sum(1 for _ in clock.steps(inputs.step_seconds))
        refuse_if_too_large(len(members.sats) + len(others.sats), steps)
        seconds = np.arange(steps, dtype=np.float64) * inputs.step_seconds
        jd, fraction0 = julian_date(start)
        for sat, name in zip([*members.sats, *others.sats], [*members.names, *others.names], strict=True):
            positions_teme(sat, jd, fraction0 + seconds / 86400.0, name)  # an object that comes down stops here

    def run(self, sim: Simulation, inputs: ApproachInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
        seconds = np.array([time for _, time in sim.steps(inputs.step_seconds)], dtype=np.float64)
        members = fleet_for_run(sim, inputs.constellation, files)
        others = _catalog(inputs, files, sim.start, sim.duration_seconds)
        _refuse_if_no_pairs(len(members.sats), len(others.sats), inputs.member_pairs)
        sats = [*members.sats, *others.sats]
        names = [*members.names, *others.names]
        refuse_if_too_large(len(sats), len(seconds))

        jd, fraction0 = julian_date(sim.start)
        found = closest_approaches(
            sats,
            names,
            len(members.sats),
            jd,
            fraction0,
            seconds,
            inputs.step_seconds,
            sim.duration_seconds,
            inputs.threshold_km,
            inputs.member_pairs,
        )
        if sim.keep_tables:
            rows = [
                [
                    short(names[one.first]),
                    short(names[one.second]),
                    "catalog" if one.second >= len(members.sats) else "constellation",
                    f"{sim.datetime_at(one.seconds):%Y-%m-%d %H:%M:%S}",
                    one.distance_km,
                ]
                for one in found[:MAX_ROWS_SHOWN]
            ]
            title = f"Closest passes, nearest first ({len(rows)} of the {len(found)} near enough to be refined)"
            sim.table(title, ["Satellite", "Other object", "Which is a", "Time (UTC)", "Distance (km)"], rows)
        if sim.keep_tables:
            from_file = [
                index for index in range(len(sats)) if index >= len(members.sats) or members.planes[index] == 0
            ]
            if from_file:
                sim.table(*element_age_table([sats[i] for i in from_file], [names[i] for i in from_file], sim))
        near = [one for one in found if one.distance_km < inputs.threshold_km]
        return {
            "closest_approach_km": found[0].distance_km,
            "pairs_under_threshold": float(len({(one.first, one.second) for one in near})),
            "approaches_under_threshold": float(len(near)),
        }
