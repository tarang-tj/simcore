"""Reference model 2: one stocked item with a reorder point, stepped one day at a time.

It exercises the stepped clock (the style an orbit propagator uses) against schedules
that can be worked out by hand.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..engine import Simulation
from ..errors import ModelError
from ..model import MetricSpec, Model, register
from ..rng import Stream

DAY_SECONDS = 86400.0


class Demand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    dist: Literal["fixed", "uniform_int"]
    units: int | None = Field(default=None, ge=0)  # for "fixed"
    low: int | None = Field(default=None, ge=0)  # for "uniform_int"
    high: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _complete(self) -> Demand:
        if self.dist == "fixed" and self.units is None:
            raise ValueError("fixed demand needs units")
        if self.dist == "uniform_int" and (self.low is None or self.high is None or self.low > self.high):
            raise ValueError("uniform_int demand needs low and high, with low not above high")
        return self

    def draw(self, stream: Stream) -> int:
        if self.dist == "fixed":
            return self.units or 0
        return stream.integer(self.low or 0, self.high or 0)


class InventoryInputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    start_on_hand: int = Field(ge=0)
    reorder_point: int = Field(ge=0)  # order when on hand plus on order is at or below this
    order_quantity: int = Field(gt=0)
    lead_time_days: int = Field(ge=1)  # an order placed on day d arrives at the start of day d + lead
    demand: Demand


@register
class ReorderPointInventory(Model[InventoryInputs]):
    name = "reference.reorder_point_inventory"
    summary = "One item, daily demand, a fixed order placed when stock falls to the reorder point."
    inputs_model = InventoryInputs
    metrics = (
        MetricSpec(name="fill_rate", unit="fraction", better="higher", description="Share of demanded units supplied"),
        MetricSpec(name="stockout_days", unit="days", better="lower", description="Days when demand was not fully met"),
        MetricSpec(
            name="mean_on_hand", unit="units", better="neutral", description="Average stock at the end of a day"
        ),
    )

    def run(self, sim: Simulation, inputs: InventoryInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
        demand = sim.stream("demand")
        on_hand = inputs.start_on_hand
        on_order = 0
        due: dict[int, int] = {}  # day -> units arriving at the start of that day
        demanded = supplied = stockout_days = on_hand_total = days = 0

        for day, _ in sim.steps(DAY_SECONDS):
            arriving = due.pop(day, 0)
            on_hand += arriving
            on_order -= arriving

            wanted = inputs.demand.draw(demand)
            given = min(on_hand, wanted)
            on_hand -= given
            demanded += wanted
            supplied += given
            if given < wanted:
                stockout_days += 1

            if on_hand + on_order <= inputs.reorder_point:
                arrival_day = day + inputs.lead_time_days
                due[arrival_day] = due.get(arrival_day, 0) + inputs.order_quantity
                on_order += inputs.order_quantity

            on_hand_total += on_hand
            days += 1

        if demanded == 0:
            raise ModelError("there was no demand in the window, so a fill rate cannot be given")
        return {
            "fill_rate": supplied / demanded,
            "stockout_days": stockout_days,
            "mean_on_hand": on_hand_total / days,
        }
