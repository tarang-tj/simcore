"""What goes wrong in a risk run: dead satellites, a plane launched late, a ground station out of service.

Each rule is deliberately simple and stated on the report:
- a failed satellite is dead for the whole window (the worst case for a failure inside it);
- a delayed plane is absent from the start of the window until the delay has passed;
- a station in an outage sees nothing for those hours.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
import numpy.typing as npt
from simcore.errors import ModelError
from simcore.rng import Stream

from .frames import Array
from .schema import OutageInputs

Flags = npt.NDArray[np.bool_]


def failed_count(fraction: float, total: int) -> int:
    """How many satellites a failure fraction kills: the nearest whole number, and never fewer than one."""
    if fraction <= 0.0:
        return 0
    return max(1, math.floor(fraction * total + 0.5 + 1e-9))  # 0.29 x 50 is 14.499999 in floating point


def check_failures(fraction: float, total: int) -> None:
    lost = failed_count(fraction, total)
    if lost >= total:
        raise ModelError(
            f"risk.failure_fraction {fraction:g} of {total} satellites kills {lost}, which leaves none to simulate"
        )


def pick_failed(stream: Stream, fraction: float, total: int) -> list[int]:
    """Positions (0-based, sorted) of the satellites that are dead in this run."""
    return sorted(stream.sample(range(total), failed_count(fraction, total)))


def availability(planes: Sequence[int], delayed_plane: int, delay_days: float, seconds: Array) -> Flags:
    """(S, T): False where a satellite of the delayed plane has not been launched yet."""
    launched = seconds >= delay_days * 86400.0
    late = np.array([plane == delayed_plane for plane in planes], dtype=np.bool_)
    return np.asarray(~late[:, None] | launched[None, :], dtype=np.bool_)


def in_outage(outages: Sequence[OutageInputs], station: str, seconds: Array) -> Flags:
    """(T,): True at the times this station is out of service."""
    out = np.zeros(seconds.shape, dtype=np.bool_)
    for outage in outages:
        if outage.station == station:
            start = outage.start_hours * 3600.0
            out |= (seconds >= start) & (seconds < start + outage.hours * 3600.0)
    return out


def sampled_days(seconds: Array, every_days: int | None) -> tuple[Array, list[int]]:
    """Keep one whole day out of every ``every_days``. Returns the kept times and where each kept day ends.

    The second value holds the index just past each block of kept times, so gaps are measured inside
    a simulated day and never across the days that were skipped.
    """
    if every_days is None:
        return seconds, [len(seconds)]
    day = np.floor(seconds / 86400.0).astype(np.int64)
    kept = seconds[day % every_days == 0]
    kept_day = np.floor(kept / 86400.0).astype(np.int64)
    ends = [int(i) + 1 for i in np.nonzero(np.diff(kept_day))[0]] + [len(kept)]
    return kept, ends
