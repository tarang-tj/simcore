"""Reference model 1: one server and one waiting line, driven by events.

It exists to test the core against answers known in advance: a schedule that can be
worked out by hand, and the textbook result for a queue with random arrivals.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..engine import Simulation
from ..errors import ModelError
from ..model import MetricSpec, Model, register
from ..rng import Stream

# At the same instant, a finishing job frees the server before a new job arrives.
DEPARTURE_FIRST = 0
ARRIVAL_SECOND = 1


class Timing(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    dist: Literal["exponential", "fixed"]
    mean_seconds: float = Field(gt=0, allow_inf_nan=False)

    def draw(self, stream: Stream) -> float:
        return self.mean_seconds if self.dist == "fixed" else stream.exponential(self.mean_seconds)


class QueueInputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    arrival: Timing  # time between one arrival and the next
    service: Timing  # time to serve one job


@register
class SingleServerQueue(Model[QueueInputs]):
    name = "reference.single_server_queue"
    summary = "One server, one waiting line, first come first served."
    inputs_model = QueueInputs
    metrics = (
        MetricSpec(
            name="mean_wait_seconds",
            unit="s",
            better="lower",
            description="Average time a job waited in line before its service began",
        ),
        MetricSpec(
            name="jobs_completed",
            unit="jobs",
            better="higher",
            description="Jobs whose service finished inside the window",
        ),
        MetricSpec(
            name="longest_line",
            unit="jobs",
            better="lower",
            description="Most jobs waiting at one time, not counting the one in service",
        ),
        MetricSpec(
            name="utilization",
            unit="fraction",
            better="neutral",
            description="Share of the window the server was busy",
        ),
    )

    def run(self, sim: Simulation, inputs: QueueInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
        arrivals = sim.stream("arrivals")
        services = sim.stream("services")
        waiting: deque[float] = deque()  # arrival times of the jobs in line
        waits: list[float] = []
        completed = 0
        longest_line = 0
        busy_seconds = 0.0
        busy_since: float | None = None

        def start_service(arrived_at: float) -> None:
            nonlocal busy_since
            waits.append(sim.now - arrived_at)
            busy_since = sim.now
            sim.after(inputs.service.draw(services), depart, priority=DEPARTURE_FIRST)

        def depart() -> None:
            nonlocal completed, busy_seconds, busy_since
            completed += 1
            if busy_since is not None:
                busy_seconds += sim.now - busy_since
            busy_since = None
            if waiting:
                start_service(waiting.popleft())

        def arrive() -> None:
            nonlocal longest_line
            sim.after(inputs.arrival.draw(arrivals), arrive, priority=ARRIVAL_SECOND)
            if busy_since is None:
                start_service(sim.now)
            else:
                waiting.append(sim.now)
                longest_line = max(longest_line, len(waiting))

        sim.after(inputs.arrival.draw(arrivals), arrive, priority=ARRIVAL_SECOND)
        sim.run()
        if busy_since is not None:  # still serving when the window closed
            busy_seconds += sim.now - busy_since
        if not waits:
            raise ModelError(
                "no job started in the window, so there is no wait to report; "
                "make the window longer or the arrivals more frequent"
            )
        return {
            "mean_wait_seconds": math.fsum(waits) / len(waits),
            "jobs_completed": completed,
            "longest_line": longest_line,
            "utilization": busy_seconds / sim.duration_seconds,
        }
