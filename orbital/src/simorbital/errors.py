"""Errors written for the person running a study, in the core's style."""

from __future__ import annotations

from simcore.errors import SimcoreError


class TleError(SimcoreError):
    """A two-line element file that cannot be used. The message names the line."""


class PropagationError(SimcoreError):
    """SGP4 could not give a position (the orbit decayed, or the elements are not physical)."""
