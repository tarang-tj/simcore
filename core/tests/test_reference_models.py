"""The reference models against answers worked out before running them."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Literal

import pytest

from simcore.engine import Simulation
from simcore.errors import ModelError
from simcore.reference.inventory import DAY_SECONDS, Demand, InventoryInputs, ReorderPointInventory
from simcore.reference.queue import QueueInputs, SingleServerQueue, Timing
from simcore.rng import derive_seed

T0 = datetime(2027, 1, 1, tzinfo=UTC)
Dist = Literal["exponential", "fixed"]


def run_queue(
    seconds: float, arrival: tuple[Dist, float], service: tuple[Dist, float], seed: int = 1
) -> Mapping[str, float]:
    inputs = QueueInputs(
        arrival=Timing(dist=arrival[0], mean_seconds=arrival[1]),
        service=Timing(dist=service[0], mean_seconds=service[1]),
    )
    return SingleServerQueue().run(Simulation(start=T0, duration_seconds=seconds, seed=seed), inputs, {})


def test_queue_schedule_worked_by_hand() -> None:
    """A job every 2 s, 3 s to serve, for 12 s.

    Arrivals at 2, 4, 6, 8, 10. Service starts at 2, 5, 8, 11, so the waits are 0, 1, 2, 3
    and the fifth job is still in line at the end: mean wait 1.5. Services finish at 5, 8, 11:
    three completed. At t = 8 a job finishes and another arrives at the same instant; the
    finish goes first, so the line is one long there and two long at t = 10. The server is
    busy from 2 to 12: ten of the twelve seconds.
    """
    result = run_queue(12.0, ("fixed", 2.0), ("fixed", 3.0))
    assert result["mean_wait_seconds"] == 1.5
    assert result["jobs_completed"] == 3
    assert result["longest_line"] == 2
    assert result["utilization"] == pytest.approx(10 / 12)


def test_queue_that_never_backs_up() -> None:
    """A job every 4 s, 3 s to serve, for 20 s: arrivals at 4, 8, 12, 16, nobody waits, busy 12 of 20 s."""
    result = run_queue(20.0, ("fixed", 4.0), ("fixed", 3.0))
    assert result == {"mean_wait_seconds": 0.0, "jobs_completed": 4, "longest_line": 0, "utilization": 0.6}


def test_a_finishing_job_frees_the_server_before_a_new_one_arrives() -> None:
    """A job every 3 s, 3 s to serve, for 15 s: every arrival lands at the instant the last job finishes.

    The rule is that the finish goes first, so each arrival finds the server free: nobody waits
    and no line ever forms. If the arrival went first, a line of one would form every time.
    Arrivals at 3, 6, 9, 12; finishes at 6, 9, 12 (the one at 15 is outside the window).
    """
    result = run_queue(15.0, ("fixed", 3.0), ("fixed", 3.0))
    assert result == {"mean_wait_seconds": 0.0, "jobs_completed": 3, "longest_line": 0, "utilization": 0.8}


def test_queue_matches_the_textbook_result_for_random_arrivals() -> None:
    """Random arrivals every 2 s on average, random service of 1 s on average.

    Queueing theory (M/M/1) gives an average wait in line of rho / (mu - lambda) with
    lambda = 0.5, mu = 1, rho = 0.5: exactly 1.0 s, and the server busy half the time.
    The tolerances are 3 percent on the wait (about 4 standard errors) and 1 percent on utilization
    (about 5): tight enough that a service time 2 percent off fails.
    """
    waits, busy = [], []
    for rep in range(30):
        result = run_queue(40_000.0, ("exponential", 2.0), ("exponential", 1.0), seed=derive_seed(99, "rep", rep))
        waits.append(result["mean_wait_seconds"])
        busy.append(result["utilization"])
    assert math.fsum(waits) / len(waits) == pytest.approx(1.0, rel=0.03)
    assert math.fsum(busy) / len(busy) == pytest.approx(0.5, rel=0.01)


def test_queue_with_no_job_says_so() -> None:
    with pytest.raises(ModelError, match="no job started"):
        run_queue(1.0, ("fixed", 5.0), ("fixed", 1.0))


def run_inventory(days: int, lead: int, demand: Demand, seed: int = 1) -> Mapping[str, float]:
    inputs = InventoryInputs(start_on_hand=50, reorder_point=20, order_quantity=40, lead_time_days=lead, demand=demand)
    sim = Simulation(start=T0, duration_seconds=days * DAY_SECONDS, seed=seed)
    return ReorderPointInventory().run(sim, inputs, {})


def test_inventory_schedule_worked_by_hand_with_a_short_lead_time() -> None:
    """Start 50, demand 10 a day, reorder at 20, order 40, lead 2 days, for 10 days.

    End-of-day stock: 40, 30, 20 (order, arrives day 4), 10, 40, 30, 20 (order, arrives day 8),
    10, 40, 30. Never short. Total 270 over 10 days: 27 on average.
    """
    result = run_inventory(10, 2, Demand(dist="fixed", units=10))
    assert result == {"fill_rate": 1.0, "stockout_days": 0, "mean_on_hand": 27.0}


def test_inventory_schedule_worked_by_hand_with_a_long_lead_time() -> None:
    """The same shop with a 4-day lead time: the day-2 order arrives on day 6, a day too late.

    End-of-day stock: 40, 30, 20, 10, 0, 0 (day 5: nothing to give), 30, 20, 10, 0.
    90 of 100 units supplied, one day short, 160 over 10 days: 16 on average.
    """
    result = run_inventory(10, 4, Demand(dist="fixed", units=10))
    assert result == {"fill_rate": 0.9, "stockout_days": 1, "mean_on_hand": 16.0}


def test_inventory_with_random_demand_stays_in_bounds_and_follows_its_seed() -> None:
    demand = Demand(dist="uniform_int", low=0, high=20)
    first = run_inventory(365, 3, demand, seed=7)
    assert first == run_inventory(365, 3, demand, seed=7)
    assert first != run_inventory(365, 3, demand, seed=8)
    assert 0.0 <= first["fill_rate"] <= 1.0
    assert 0 <= first["stockout_days"] <= 365


def test_inventory_with_no_demand_says_so() -> None:
    with pytest.raises(ModelError, match="no demand"):
        run_inventory(5, 2, Demand(dist="fixed", units=0))
