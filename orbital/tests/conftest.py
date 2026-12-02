"""Shared pieces: the published SGP4 verification data that ships inside the sgp4 package, and a scenario writer."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sgp4
import yaml

SGP4_DIR = Path(sgp4.__file__).parent
VERIFICATION_TLES = (SGP4_DIR / "SGP4-VER.TLE").read_text(encoding="ascii").splitlines()

ScenarioWriter = Callable[..., Path]

EQUATOR_POINT = {
    "lat_min_deg": 0.0,
    "lat_max_deg": 0.0,
    "lon_min_deg": -100.0,
    "lon_max_deg": -100.0,
    "resolution_deg": 1.0,
}
BASE: dict[str, Any] = {
    "schema_version": 1,
    "name": "Orbital test",
    "model": "orbital.constellation_coverage",
    "seed": 5,
    "window": {"start": "2027-03-01T00:00:00Z", "days": 1},
    "monte_carlo": {"runs": 2},
    "inputs": {
        "constellation": {
            "kind": "walker",
            "planes": 1,
            "sats_per_plane": 1,
            "altitude_km": 550.0,
            "inclination_deg": 0.0,
            "phasing": 0,
            "unknown_start": False,
        },
        "min_elevation_deg": 10.0,
        "step_seconds": 10.0,
        "grid": EQUATOR_POINT,
        "stations": [{"name": "Equator", "lat_deg": 0.0, "lon_deg": -100.0, "min_elevation_deg": 10.0}],
    },
    "assumptions": ["A test scenario."],
    "data_sources": [],
}


def verification_tle(catalog_number: str) -> tuple[str, str]:
    """The two element lines of one published verification case (the file adds test columns after column 69)."""
    index = next(i for i, line in enumerate(VERIFICATION_TLES) if line.startswith(f"1 {catalog_number}"))
    return VERIFICATION_TLES[index][:69], VERIFICATION_TLES[index + 1][:69]


def _merge(target: dict[str, Any], changes: dict[str, Any]) -> None:
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = value


@pytest.fixture
def write_scenario(tmp_path: Path) -> ScenarioWriter:
    def write(changes: dict[str, Any] | None = None, name: str = "scenario.yaml") -> Path:
        data = copy.deepcopy(BASE)
        _merge(data, changes or {})
        path = tmp_path / name
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return path

    return write
