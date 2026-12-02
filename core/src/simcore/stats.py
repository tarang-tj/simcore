"""Ranges across runs. A single number is never reported without one."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Better = Literal["higher", "lower", "neutral"]


@dataclass(frozen=True)
class Summary:
    n: int
    median: float
    p10: float
    p90: float
    minimum: float
    maximum: float
    mean: float
    worst: float | None  # the worst run seen; None when the metric has no better direction


def percentile(ordered: Sequence[float], q: float) -> float:
    """The q-th quantile (q from 0 to 1) of values already sorted low to high.

    Linear interpolation between the two nearest ranks, with rank = q * (n - 1). This is
    the common "linear" method, so results match a spreadsheet's PERCENTILE.INC.
    """
    if not ordered:
        raise ValueError("there are no values")
    if not 0.0 <= q <= 1.0:
        raise ValueError("q must be between 0 and 1")
    position = q * (len(ordered) - 1)
    lower = math.floor(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def summarize(values: Sequence[float], better: Better) -> Summary:
    if len(values) < 2:
        raise ValueError("a range needs at least two runs")
    ordered = sorted(values)
    worst = None if better == "neutral" else (ordered[0] if better == "higher" else ordered[-1])
    return Summary(
        n=len(ordered),
        median=percentile(ordered, 0.5),
        p10=percentile(ordered, 0.1),
        p90=percentile(ordered, 0.9),
        minimum=ordered[0],
        maximum=ordered[-1],
        mean=math.fsum(ordered) / len(ordered),
        worst=worst,
    )
