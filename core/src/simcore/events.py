"""The event queue for discrete-event models."""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable
from dataclasses import dataclass, field

Handler = Callable[[], None]


@dataclass(slots=True)
class EventHandle:
    """What scheduling returns. Call ``cancel()`` to stop the event from firing."""

    time: float
    priority: int
    seq: int
    handler: Handler = field(repr=False)
    cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True


class EventQueue:
    """Events come out by time, then by priority (lower first), then in the order they were added.

    The third rule matters: two events at the same time and priority always fire in the
    same order, so a run never depends on how the heap happens to arrange ties.
    """

    def __init__(self) -> None:
        self._heap: list[tuple[float, int, int, EventHandle]] = []
        self._next_seq = 0

    def push(self, time: float, handler: Handler, priority: int = 0) -> EventHandle:
        if math.isnan(time) or math.isinf(time):
            raise ValueError("an event time must be a finite number")
        handle = EventHandle(time, priority, self._next_seq, handler)
        heapq.heappush(self._heap, (time, priority, self._next_seq, handle))
        self._next_seq += 1
        return handle

    def _drop_cancelled(self) -> None:
        while self._heap and self._heap[0][3].cancelled:
            heapq.heappop(self._heap)

    def next_time(self) -> float | None:
        self._drop_cancelled()
        return self._heap[0][0] if self._heap else None

    def pop(self) -> EventHandle | None:
        self._drop_cancelled()
        return heapq.heappop(self._heap)[3] if self._heap else None

    def __len__(self) -> int:
        return sum(1 for entry in self._heap if not entry[3].cancelled)
