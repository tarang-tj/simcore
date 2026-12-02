"""One run: a clock, an event queue and named random streams.

Time is seconds from the start of the scenario window, and the window is half-open:
an event or a step at exactly the end time is outside the run. Both time styles use it,
so a stepped model and an event model agree on what "inside the window" means.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from datetime import datetime, timedelta

from .errors import SimulationError
from .events import EventHandle, EventQueue, Handler
from .rng import Stream, derive_seed

DEFAULT_MAX_EVENTS = 50_000_000


class Simulation:
    def __init__(
        self,
        *,
        start: datetime,
        duration_seconds: float,
        seed: int,
        max_events: int = DEFAULT_MAX_EVENTS,
        keep_tables: bool = True,
    ) -> None:
        if start.utcoffset() is None:
            raise SimulationError("the start time needs a time zone")
        if not (math.isfinite(duration_seconds) and duration_seconds > 0):
            raise SimulationError("the run length must be a number greater than 0")
        self.start = start
        self.duration_seconds = float(duration_seconds)
        self.seed = seed
        self.events_processed = 0
        self._now = 0.0
        self._queue = EventQueue()
        self._streams: dict[str, Stream] = {}
        self._max_events = max_events
        self._style: str | None = None  # 'events' or 'steps': a run uses one, never both
        self.tables: list[tuple[object, object, object]] = []  # checked by the Monte Carlo runner
        self.keep_tables = keep_tables  # False in every run but the first: a model can skip the work

    def _use(self, style: str) -> None:
        if self._style is not None and self._style != style:
            raise SimulationError(
                "a model must use either events (at, after, run) or steps in one run, not both: "
                "an event would never fire while stepping, and the clock would jump back"
            )
        self._style = style

    @property
    def now(self) -> float:
        """Seconds since the start of the window."""
        return self._now

    def datetime_at(self, seconds: float) -> datetime:
        return self.start + timedelta(seconds=seconds)

    def stream(self, name: str) -> Stream:
        """The random stream for one purpose. The same name always returns the same stream."""
        if name not in self._streams:
            self._streams[name] = Stream(derive_seed(self.seed, "stream", name), name)
        return self._streams[name]

    def table(self, title: str, columns: object, rows: object) -> None:
        """Add a detail table to the report (a pass list, say). Only run 0's tables are kept."""
        if self.keep_tables:
            self.tables.append((title, columns, rows))

    # Discrete-event style -------------------------------------------------

    def at(self, time: float, handler: Handler, *, priority: int = 0) -> EventHandle:
        """Schedule ``handler`` at an absolute time. Events at or after the end never fire."""
        self._use("events")
        if math.isnan(time) or math.isinf(time):
            raise SimulationError("an event needs a finite time")
        if time < self._now:
            raise SimulationError(f"cannot schedule an event in the past (now {self._now}, asked for {time})")
        return self._queue.push(time, handler, priority)

    def after(self, delay: float, handler: Handler, *, priority: int = 0) -> EventHandle:
        if math.isnan(delay) or delay < 0:
            raise SimulationError(f"a delay must be zero or greater (got {delay})")
        return self.at(self._now + delay, handler, priority=priority)

    def run(self) -> None:
        """Fire events in order until none is left inside the window, then stop the clock at the end."""
        self._use("events")
        while True:
            next_time = self._queue.next_time()
            if next_time is None or next_time >= self.duration_seconds:
                break
            event = self._queue.pop()
            if event is None:  # cannot happen: next_time just saw it
                break
            self._now = event.time
            self.events_processed += 1
            if self.events_processed > self._max_events:
                raise SimulationError(
                    f"stopped after {self._max_events:,} events; the model is probably scheduling without end"
                )
            event.handler()
        self._now = self.duration_seconds

    # Discrete-time style --------------------------------------------------

    def steps(self, step_seconds: float) -> Iterator[tuple[int, float]]:
        """Yield (index, time) for each step in the window. Time is index * step, so it never drifts.

        ``now`` follows the step being yielded. A run can be stepped through once.
        """
        if self._style == "steps":
            raise SimulationError("this run has already been stepped through")
        self._use("steps")
        if not (math.isfinite(step_seconds) and step_seconds > 0):
            raise SimulationError("the step length must be a number greater than 0")
        return self._step(step_seconds)

    def _step(self, step_seconds: float) -> Iterator[tuple[int, float]]:
        index = 0
        while (time := index * step_seconds) < self.duration_seconds:
            self._now = time
            yield index, time
            index += 1
        self._now = self.duration_seconds
