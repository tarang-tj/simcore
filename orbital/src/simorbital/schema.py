"""Inputs of the constellation coverage model, checked before anything is propagated."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

_STRICT = ConfigDict(extra="forbid", strict=True, frozen=True)


class WalkerInputs(BaseModel):
    model_config = _STRICT

    kind: Literal["walker"]
    planes: int = Field(ge=1, le=100)
    sats_per_plane: int = Field(ge=1, le=200)
    altitude_km: float = Field(ge=200.0, le=2000.0)  # low Earth orbit; SGP4's near-Earth model
    inclination_deg: float = Field(ge=0.0, le=180.0)
    phasing: int = Field(ge=0)
    raan_spread_deg: float = Field(default=360.0, gt=0.0, le=360.0)  # 360 = Walker delta, 180 = Walker star
    unknown_start: bool = True  # each run turns the whole constellation by a random angle

    @model_validator(mode="after")
    def _phasing_fits(self) -> WalkerInputs:
        if self.phasing >= self.planes:
            raise ValueError(f"phasing must be from 0 to planes - 1 ({self.planes - 1}), got {self.phasing}")
        return self


class TleInputs(BaseModel):
    model_config = _STRICT

    kind: Literal["tle"]
    file: str = Field(min_length=1)  # a name listed under input_files in the scenario
    max_element_age_days: float = Field(default=14.0, gt=0.0, le=365.0)


class GridInputs(BaseModel):
    model_config = _STRICT

    lat_min_deg: float = Field(ge=-90.0, le=90.0)
    lat_max_deg: float = Field(ge=-90.0, le=90.0)
    lon_min_deg: float = Field(ge=-180.0, le=180.0)
    lon_max_deg: float = Field(ge=-180.0, le=180.0)
    resolution_deg: float = Field(gt=0.0, le=30.0)

    @model_validator(mode="after")
    def _ordered(self) -> GridInputs:
        if self.lat_max_deg < self.lat_min_deg or self.lon_max_deg < self.lon_min_deg:
            raise ValueError("the grid needs lat_min at or below lat_max and lon_min at or below lon_max")
        return self


class StationInputs(BaseModel):
    model_config = _STRICT

    name: str = Field(min_length=1)
    lat_deg: float = Field(ge=-90.0, le=90.0)
    lon_deg: float = Field(ge=-180.0, le=180.0)
    alt_m: float = Field(default=0.0, ge=-500.0, le=9000.0)
    min_elevation_deg: float = Field(ge=0.0, lt=90.0)


class CoverageInputs(BaseModel):
    model_config = _STRICT

    constellation: Annotated[WalkerInputs | TleInputs, Field(discriminator="kind")]
    min_elevation_deg: float = Field(ge=0.0, lt=90.0)  # the mask for grid points
    step_seconds: float = Field(ge=1.0, le=600.0)
    grid: GridInputs
    stations: list[StationInputs] = Field(min_length=1, max_length=50)
