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

    name: str = Field(min_length=1, max_length=80)
    lat_deg: float = Field(ge=-90.0, le=90.0)
    lon_deg: float = Field(ge=-180.0, le=180.0)
    alt_m: float = Field(default=0.0, ge=-500.0, le=9000.0)
    min_elevation_deg: float = Field(ge=0.0, lt=90.0)


class LaunchDelayInputs(BaseModel):
    model_config = _STRICT

    plane: int = Field(ge=1)  # 1 is the first plane of the Walker pattern
    days: float = Field(gt=0.0, le=3650.0)  # the plane is absent for this long from the start of the window


class OutageInputs(BaseModel):
    model_config = _STRICT

    station: str = Field(min_length=1)
    start_hours: float = Field(ge=0.0)  # from the start of the window
    hours: float = Field(gt=0.0)


class RiskInputs(BaseModel):
    """What goes wrong. Everything is off by default, so a scenario without this block is the plain design."""

    model_config = _STRICT

    failure_fraction: float = Field(default=0.0, ge=0.0, le=0.5)  # share of satellites dead for the whole window
    launch_delay: LaunchDelayInputs | None = None
    station_outages: list[OutageInputs] = Field(default_factory=list, max_length=20)


class CoverageInputs(BaseModel):
    model_config = _STRICT

    constellation: Annotated[WalkerInputs | TleInputs, Field(discriminator="kind")]
    min_elevation_deg: float = Field(ge=0.0, lt=90.0)  # the mask for grid points
    step_seconds: float = Field(ge=1.0, le=600.0)
    grid: GridInputs
    stations: list[StationInputs] = Field(min_length=1, max_length=50)
    risk: RiskInputs = Field(default_factory=RiskInputs)
    sample_every_days: int | None = Field(default=None, ge=2, le=365)  # simulate one whole day out of every N

    @model_validator(mode="after")
    def _risk_fits(self) -> CoverageInputs:
        names = [station.name for station in self.stations]
        if self.risk.station_outages and self.sample_every_days is not None:
            raise ValueError(
                "risk.station_outages cannot be used with sample_every_days: an outage of some hours would land on "
                "one simulated day and be counted as if it happened every sampled day. Run it on a short window instead"
            )
        for outage in self.risk.station_outages:
            if outage.station not in names:
                raise ValueError(f"risk.station_outages names '{outage.station}', which is not one of the stations")
        if self.risk.station_outages and len(set(names)) != len(names):
            raise ValueError("two stations share a name, so an outage cannot say which one it means")
        delay = self.risk.launch_delay
        if delay is not None:
            if not isinstance(self.constellation, WalkerInputs):
                raise ValueError(
                    "risk.launch_delay needs a Walker constellation: a TLE file does not say what a plane is"
                )
            if delay.plane > self.constellation.planes:
                raise ValueError(
                    f"risk.launch_delay.plane must be from 1 to {self.constellation.planes}, got {delay.plane}"
                )
        return self


class CatalogInputs(BaseModel):
    model_config = _STRICT

    file: str = Field(min_length=1)  # a TLE file listed under input_files: debris or other objects to screen against
    max_element_age_days: float = Field(default=14.0, gt=0.0, le=365.0)


class ApproachInputs(BaseModel):
    model_config = _STRICT

    constellation: Annotated[WalkerInputs | TleInputs, Field(discriminator="kind")]
    catalog: CatalogInputs | None = None
    member_pairs: bool = True  # also screen the constellation's satellites against each other
    step_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    threshold_km: float = Field(default=10.0, gt=0.0, le=1000.0)  # a pass closer than this is counted

    @model_validator(mode="after")
    def _something_to_screen(self) -> ApproachInputs:
        if not self.member_pairs and self.catalog is None:
            raise ValueError("there is nothing to screen: turn member_pairs on or name a catalog file")
        return self
