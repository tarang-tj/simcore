"""Run a scenario many times and report ranges.

Run number i always uses the same seed, whatever the total number of runs, so the first
50 runs of a 500-run study are exactly the 50 runs of a 50-run study.
"""

from __future__ import annotations

import hashlib
import json
import numbers
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .engine import Simulation
from .errors import ModelError, SimcoreError
from .model import ModelType
from .rng import Stream, derive_seed
from .scenario import LoadedScenario
from .schema import ChoiceVary, NormalVary, UniformVary
from .stats import Summary, summarize
from .tables import Table, checked_tables, tables_json

RESULTS_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Replication:
    index: int
    seed: int
    varied: dict[str, Any]
    metrics: dict[str, float]
    tables: tuple[Table, ...] = ()  # kept for run 0 only


@dataclass(frozen=True)
class MonteCarloResult:
    loaded: LoadedScenario
    replications: tuple[Replication, ...]
    summary: dict[str, Summary]


def replication_seed(root_seed: int, index: int) -> int:
    return derive_seed(root_seed, "replication", index)


def draw_overrides(loaded: LoadedScenario, seed: int) -> dict[str, Any]:
    """This run's values for the inputs listed under monte_carlo.vary, in a fixed order."""
    stream = Stream(derive_seed(seed, "vary"), "vary")
    overrides: dict[str, Any] = {}
    for path in sorted(loaded.scenario.monte_carlo.vary):
        spec = loaded.scenario.monte_carlo.vary[path]
        if isinstance(spec, UniformVary):
            overrides[path] = stream.uniform(spec.low, spec.high)
        elif isinstance(spec, NormalVary):
            value = stream.normal(spec.mean, spec.sd)
            if spec.min is not None:
                value = max(value, spec.min)
            if spec.max is not None:
                value = min(value, spec.max)
            overrides[path] = value
        elif isinstance(spec, ChoiceVary):
            overrides[path] = stream.choice(spec.values)
    return overrides


LARGEST_METRIC = 1e300  # beyond this, adding up the runs of a study overflows


def _checked_metrics(model: ModelType, raw: Mapping[str, float], index: int) -> dict[str, float]:
    """Exactly the declared metrics, each a finite number. Anything else stops the study."""
    expected = [metric.name for metric in model.metrics]
    if not isinstance(raw, Mapping):
        raise ModelError(
            f"model '{model.name}' returned {type(raw).__name__} in run {index}; "
            "it must return a value for each metric by name"
        )
    missing = sorted(set(expected) - set(raw))
    unexpected = sorted(set(raw) - set(expected))
    if missing or unexpected:
        raise ModelError(
            f"model '{model.name}' returned the wrong metrics in run {index}: "
            f"missing {missing or 'none'}, not declared {unexpected or 'none'}"
        )
    metrics: dict[str, float] = {}
    for name in expected:
        value = raw[name]
        # numbers.Real also covers the float and integer types of numeric libraries
        try:
            usable = (
                not isinstance(value, bool)
                and isinstance(value, numbers.Real)
                and abs(float(value)) <= LARGEST_METRIC  # NaN and infinity fail this comparison too
            )
        except OverflowError:  # a whole number too large to be a float
            usable = False
        if not usable:
            shown = repr(value) if len(repr(value)) <= 40 else repr(value)[:37] + "..."
            raise ModelError(
                f"model '{model.name}' returned {shown} for '{name}' in run {index}; "
                f"every metric must be a finite number no larger than {LARGEST_METRIC:g}"
            )
        metrics[name] = float(value)
    return metrics


def run_replication(loaded: LoadedScenario, index: int) -> Replication:
    seed = replication_seed(loaded.scenario.seed, index)
    varied = draw_overrides(loaded, seed)
    inputs = loaded.inputs_for(varied, where=f"run {index}")
    sim = Simulation(
        start=loaded.scenario.window.start,
        duration_seconds=loaded.scenario.window.duration_seconds,
        seed=seed,
        keep_tables=index == 0,
    )
    try:
        raw = loaded.model().run(sim, inputs, loaded.file_paths())
    except SimcoreError as exc:
        raise ModelError(f"run {index} (seed {seed}): {exc}") from None
    except Exception as exc:  # whatever a model does wrong, the user learns which run and which seed
        raise ModelError(
            f"model '{loaded.model.name}' failed in run {index} (seed {seed}): {type(exc).__name__}: {exc}"
        ) from exc
    tables = checked_tables(loaded.model.name, sim.tables)  # empty after run 0: the run was told not to keep any
    return Replication(index, seed, varied, _checked_metrics(loaded.model, raw, index), tables)


def check_model(loaded: LoadedScenario) -> None:
    """Let the model refuse, before run 0, what it would refuse in every run."""
    window = loaded.scenario.window
    try:
        loaded.model().check(window.start, window.duration_seconds, loaded.inputs, loaded.file_paths())
    except SimcoreError as exc:
        raise ModelError(str(exc)) from None


def run_monte_carlo(loaded: LoadedScenario, *, progress: Callable[[int, int], None] | None = None) -> MonteCarloResult:
    runs = loaded.scenario.monte_carlo.runs
    replications: list[Replication] = []
    for index in range(runs):
        replications.append(run_replication(loaded, index))
        if progress is not None:
            progress(index + 1, runs)
    summary = {
        metric.name: summarize([rep.metrics[metric.name] for rep in replications], metric.better)
        for metric in loaded.model.metrics
    }
    return MonteCarloResult(loaded, tuple(replications), summary)


def results_dict(result: MonteCarloResult) -> dict[str, Any]:
    """Everything a run produced, and nothing that changes between identical runs (no clock, no paths)."""
    scenario = result.loaded.scenario
    out: dict[str, Any] = {
        "schema_version": RESULTS_SCHEMA_VERSION,
        "scenario": {
            "name": scenario.name,
            "sha256": result.loaded.sha256,
            "inputs_sha256": result.loaded.inputs_sha256,
            "model": scenario.model,
            "seed": scenario.seed,
            "window": {"start": scenario.window.start.isoformat(), "days": scenario.window.days},
        },
        "runs": len(result.replications),
        "metrics": [metric.model_dump() for metric in result.loaded.model.metrics],
        "replications": [
            # seeds are 128-bit, so they are written as text to survive JSON readers that use doubles
            {"index": rep.index, "seed": str(rep.seed), "varied": rep.varied, "metrics": rep.metrics}
            for rep in result.replications
        ],
        "summary": {
            name: {
                "n": s.n,
                "median": s.median,
                "p10": s.p10,
                "p90": s.p90,
                "min": s.minimum,
                "max": s.maximum,
                "mean": s.mean,
                "worst": s.worst,
            }
            for name, s in result.summary.items()
        },
    }
    first = result.replications[0]
    if first.tables:  # absent when a model adds none, so older results keep their hash
        out["tables"] = {"run": first.index, "seed": str(first.seed), "items": tables_json(first.tables)}
    return out


def results_bytes(results: Mapping[str, Any]) -> bytes:
    return (json.dumps(results, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def results_sha256(results: Mapping[str, Any]) -> str:
    return hashlib.sha256(results_bytes(results)).hexdigest()
