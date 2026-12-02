"""Number formatting and the small inline SVG chart used in the report."""

from __future__ import annotations

import html
import math
from collections.abc import Mapping, Sequence
from typing import Any


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def format_number(value: float) -> str:
    if value == 0:
        return "0"
    size = abs(value)
    if size >= 1e6 or size < 1e-3:
        return f"{value:.3e}"
    if size >= 1000:
        return f"{value:,.0f}"
    if float(value).is_integer():
        return f"{value:.0f}"
    return f"{value:.4g}"


def histogram(values: Sequence[float], summary: Mapping[str, Any]) -> str:
    low, high = min(values), max(values)
    if high == low:
        return f'<p class="flat">All {len(values)} runs gave {esc(format_number(low))}.</p>'
    width, height, pad, base = 250, 76, 4, 60
    bins = max(6, min(24, round(math.sqrt(len(values)))))
    counts = [0] * bins
    for value in values:
        counts[min(int((value - low) / (high - low) * bins), bins - 1)] += 1
    scale = (width - 2 * pad) / (high - low)
    bar = (width - 2 * pad) / bins
    tallest = max(counts)

    def x(value: float) -> float:
        return pad + (value - low) * scale

    band_width = max(x(summary["p90"]) - x(summary["p10"]), 1.0)
    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
        'aria-label="Spread of the runs: bars count runs, shading is the 10th to 90th percentile, '
        'the line is the median">',
        f'<rect class="band" x="{x(summary["p10"]):.1f}" y="2" width="{band_width:.1f}" height="{base - 2}"/>',
    ]
    for index, count in enumerate(counts):
        bar_height = (base - 6) * count / tallest
        parts.append(
            f'<rect class="bar" x="{pad + index * bar + 0.5:.1f}" y="{base - bar_height:.1f}" '
            f'width="{max(bar - 1, 0.5):.1f}" height="{bar_height:.1f}"/>'
        )
    median_x = x(summary["median"])
    parts += [
        f'<line class="median" x1="{median_x:.1f}" x2="{median_x:.1f}" y1="2" y2="{base}"/>',
        f'<line class="axis" x1="{pad}" x2="{width - pad}" y1="{base}" y2="{base}"/>',
        f'<text x="{pad}" y="{height - 4}">{esc(format_number(low))}</text>',
        f'<text x="{width - pad}" y="{height - 4}" text-anchor="end">{esc(format_number(high))}</text>',
        "</svg>",
    ]
    return "".join(parts)


def range_bar(low: float, high: float, p10: float, p90: float, median: float) -> str:
    """One run's 10th to 90th percentile band and median on an axis from ``low`` to ``high``.

    Every row of a comparison uses the same axis, so the bars can be read against each other.
    """
    width, height, pad = 220, 18, 4
    span = high - low
    if span <= 0:
        return ""

    def x(value: float) -> float:
        return pad + (value - low) / span * (width - 2 * pad)

    return (
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
        'aria-label="Shading is the 10th to 90th percentile, the line is the median">'
        f'<line class="axis" x1="{pad}" x2="{width - pad}" y1="{height - 2}" y2="{height - 2}"/>'
        f'<rect class="band" x="{x(p10):.1f}" y="3" width="{max(x(p90) - x(p10), 1.0):.1f}" height="{height - 6}"/>'
        f'<line class="median" x1="{x(median):.1f}" x2="{x(median):.1f}" y1="1" y2="{height - 2}"/>'
        "</svg>"
    )
