"""The scenario schema: what a scenario file may contain.

No unknown fields and no silent type coercion: a typo or a quoted number is an error,
because a scenario that is quietly misread produces results nobody asked for.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_SEED = 2**53  # stays exact in JSON and in JavaScript
_WHEN_HINT = "write it like 2027-01-01T00:00:00Z"


def _parse_when(value: object) -> object:
    """Accept a quoted ISO date-time as well as one YAML has already parsed."""
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            raise ValueError(f"is not a date and time; {_WHEN_HINT}") from None
    if isinstance(value, date) and not isinstance(value, datetime):
        raise ValueError(f"needs a time and a time zone; {_WHEN_HINT}")
    return value


def _require_zone(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError(f"needs a time zone; {_WHEN_HINT}")
    return value


class _Strict(BaseModel):
    """No unknown fields and no silent type coercion: a typo or a quoted number is an error."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Window(_Strict):
    start: datetime
    days: float = Field(gt=0, le=3650, allow_inf_nan=False)

    _parse = field_validator("start", mode="before")(_parse_when)
    _zone = field_validator("start")(_require_zone)

    @model_validator(mode="after")
    def _long_enough(self) -> Window:
        if self.duration_seconds < 1.0:
            raise ValueError("the window must be at least one second long (days is about 0.0000116 or more)")
        return self

    @property
    def duration_seconds(self) -> float:
        # rounded to a microsecond: 1.1 * 86400 is 95040.00000000001 in floating point, one step too many
        return round(self.days * 86400.0, 6)


class UniformVary(_Strict):
    dist: Literal["uniform"]
    low: float = Field(allow_inf_nan=False)
    high: float = Field(allow_inf_nan=False)

    @model_validator(mode="after")
    def _ordered(self) -> UniformVary:
        if not self.low < self.high:
            raise ValueError("low must be less than high")
        return self


class NormalVary(_Strict):
    dist: Literal["normal"]
    mean: float = Field(allow_inf_nan=False)
    sd: float = Field(gt=0, allow_inf_nan=False)
    # draws outside min/max are clipped to the limit, not redrawn
    min: float | None = Field(default=None, allow_inf_nan=False)
    max: float | None = Field(default=None, allow_inf_nan=False)

    @model_validator(mode="after")
    def _ordered(self) -> NormalVary:
        if self.min is not None and self.max is not None and not self.min < self.max:
            raise ValueError("min must be less than max")
        return self


class ChoiceVary(_Strict):
    dist: Literal["choice"]
    values: list[int | float | str | bool] = Field(min_length=1)


VarySpec = Annotated[UniformVary | NormalVary | ChoiceVary, Field(discriminator="dist")]


class MonteCarlo(_Strict):
    runs: int = Field(ge=2, le=100_000)  # at least two, or there is no range to report
    vary: dict[str, VarySpec] = Field(default_factory=dict)


class DataSource(_Strict):
    name: str = Field(min_length=1)
    kind: Literal["real", "synthetic"]
    origin: str = Field(min_length=1)
    fetched_at: datetime | None = None
    generator: str | None = None
    seed: int | None = None
    note: str | None = None

    _parse = field_validator("fetched_at", mode="before")(_parse_when)

    @model_validator(mode="after")
    def _honest(self) -> DataSource:
        if self.kind == "real" and self.fetched_at is None:
            raise ValueError("a real data source needs fetched_at, so the report can show how old it is")
        if self.kind == "real" and self.fetched_at is not None:
            _require_zone(self.fetched_at)
        if self.kind == "synthetic" and (self.generator is None or self.seed is None):
            raise ValueError("a synthetic data source needs generator and seed, so it can be made again")
        return self


class Scenario(_Strict):
    schema_version: Literal[1]

    @field_validator("schema_version", mode="before")
    @classmethod
    def _whole_number(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, int):  # true == 1 and 1.0 == 1 in Python
            raise ValueError("must be the whole number 1")
        return value

    name: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1)
    seed: int = Field(ge=0, lt=MAX_SEED)
    window: Window
    monte_carlo: MonteCarlo
    inputs: dict[str, Any]
    input_files: dict[str, str] = Field(default_factory=dict)
    assumptions: list[str]
    data_sources: list[DataSource]
