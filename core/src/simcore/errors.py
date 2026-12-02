"""Errors meant for the person running a simulation, never a stack trace."""

from __future__ import annotations

from collections.abc import Sequence


class SimcoreError(Exception):
    """Base class: the message is written to be read by a user."""


class ScenarioError(SimcoreError):
    """A scenario file that cannot be used. Carries every problem found, not just the first."""

    def __init__(self, problems: Sequence[str], source: str = "scenario") -> None:
        self.problems = list(problems)
        self.source = source
        super().__init__(f"{source}: " + "; ".join(self.problems))


class ModelError(SimcoreError):
    """A model that is unknown, or that returned something it should not have."""


class SimulationError(SimcoreError):
    """A run that asked the engine for something impossible."""


class StoreError(SimcoreError):
    """A stored run that is missing, incomplete, or was changed after it was saved."""
