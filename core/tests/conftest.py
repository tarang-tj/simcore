from __future__ import annotations

import copy
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest
import yaml

BASE: dict[str, Any] = {
    "schema_version": 1,
    "name": "Test queue",
    "model": "reference.single_server_queue",
    "seed": 11,
    "window": {"start": "2027-01-01T00:00:00Z", "days": 1},
    "monte_carlo": {"runs": 5},
    "inputs": {
        "arrival": {"dist": "exponential", "mean_seconds": 600.0},
        "service": {"dist": "exponential", "mean_seconds": 300.0},
    },
    "assumptions": ["Arrivals are random."],
    "data_sources": [
        {
            "name": "Timings",
            "kind": "synthetic",
            "origin": "made for the tests",
            "generator": "simcore tests",
            "seed": 11,
        }
    ],
}


def merged(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge dictionaries; any other value (lists included) replaces what was there."""
    out = copy.deepcopy(base)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merged(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


ScenarioWriter = Callable[..., Path]


@pytest.fixture
def write_scenario(tmp_path: Path) -> ScenarioWriter:
    def write(
        changes: dict[str, Any] | None = None,
        *,
        replace: dict[str, Any] | None = None,
        remove: Iterable[str] = (),
        name: str = "scenario.yaml",
    ) -> Path:
        """``changes`` is merged into the base; ``replace`` swaps whole top-level fields; ``remove`` deletes."""
        data = merged(BASE, changes or {})
        data.update(copy.deepcopy(replace or {}))
        for dotted in remove:
            *parents, last = dotted.split(".")
            target = data
            for part in parents:
                target = target[part]
            del target[last]
        path = tmp_path / name
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return path

    return write


@pytest.fixture
def write_text(tmp_path: Path) -> Callable[[str], Path]:
    def write(text: str) -> Path:
        path = tmp_path / "raw.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    return write
