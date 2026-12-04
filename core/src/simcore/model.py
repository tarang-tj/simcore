"""What a model must provide, and the registry that finds one by name.

A model declares its inputs (a schema) and its metrics (name, unit, and which direction
is better). The direction is what lets a report name a worst case honestly.

Models from other packages are found through the ``simcore.models`` entry-point group,
so a scenario file can only name a model that an installed package has declared. A
scenario file can never make the core import an arbitrary module.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import datetime
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field

from .engine import Simulation
from .errors import ModelError
from .stats import Better


class MetricSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    unit: str
    better: Better
    description: str = Field(min_length=1)


class Model[InputsT: BaseModel](ABC):
    """Subclass this, fill in the four class attributes, and write ``run``."""

    name: ClassVar[str]
    summary: ClassVar[str]
    inputs_model: ClassVar[type[BaseModel]]
    metrics: ClassVar[tuple[MetricSpec, ...]]

    @abstractmethod
    def run(self, sim: Simulation, inputs: InputsT, files: Mapping[str, Path]) -> Mapping[str, float]:
        """Run once and return one finite number for every declared metric."""

    def check(self, start: datetime, duration_seconds: float, inputs: InputsT, files: Mapping[str, Path]) -> None:
        """Raise ModelError for anything ``run`` would refuse whatever the seed (a study too large, a stale file).

        Called once when a scenario is validated or about to run, so the problem shows before run 0.
        """
        return None


ModelType = type[Model[Any]]

_REGISTRY: dict[str, ModelType] = {}
_PLUGIN_PROBLEMS: list[str] = []
_plugins_loaded = False
_plugins_loading = False
_PLUGIN_LOCK = threading.RLock()


def register[M: ModelType](cls: M) -> M:
    """Class decorator: make a model available to scenario files under ``cls.name``."""
    names = [metric.name for metric in cls.metrics]
    if not names:
        raise ModelError(f"model '{cls.name}' declares no metrics")
    if len(set(names)) != len(names):
        raise ModelError(f"model '{cls.name}' declares the same metric twice")
    existing = _REGISTRY.get(cls.name)
    if existing is not None and existing is not cls:
        raise ModelError(f"a different model is already registered as '{cls.name}'")
    _REGISTRY[cls.name] = cls
    return cls


def _load_plugins() -> None:
    global _plugins_loaded, _plugins_loading
    if _plugins_loaded:
        return
    # One thread loads; any other waits here until it is done, so none is told a model is unknown while its
    # package is still being imported. A plugin that asks for models as it is imported is on the loading
    # thread: it is let through with what is registered so far, as waiting for itself would never end.
    with _PLUGIN_LOCK:
        if _plugins_loaded or _plugins_loading:
            return
        _plugins_loading = True
        try:
            for entry in entry_points(group="simcore.models"):
                try:  # a broken plugin, at load or at registration, must not hide the models that do work
                    loaded = entry.load()
                    if not (isinstance(loaded, type) and issubclass(loaded, Model)):
                        _PLUGIN_PROBLEMS.append(f"plugin '{entry.name}' is not a simcore Model class")
                        continue
                    register(loaded)
                except Exception as exc:
                    _PLUGIN_PROBLEMS.append(f"plugin '{entry.name}' could not be loaded ({type(exc).__name__}: {exc})")
        finally:
            _plugins_loading = False
            _plugins_loaded = True


def known_models() -> list[str]:
    _load_plugins()
    return sorted(_REGISTRY)


def get_model(name: str) -> ModelType:
    _load_plugins()
    if name in _REGISTRY:
        return _REGISTRY[name]
    known = ", ".join(sorted(_REGISTRY)) or "none"
    extra = f" Also: {'; '.join(_PLUGIN_PROBLEMS)}." if _PLUGIN_PROBLEMS else ""
    raise ModelError(f"unknown model '{name}'. Known models: {known}.{extra}")
