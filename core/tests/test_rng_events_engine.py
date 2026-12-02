from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest

from simcore.engine import Simulation
from simcore.errors import SimulationError
from simcore.events import EventQueue
from simcore.rng import Stream, derive_seed

T0 = datetime(2027, 1, 1, tzinfo=UTC)


# Random streams --------------------------------------------------------------


def test_known_values_never_change() -> None:
    """If this fails, old runs can no longer be repeated. Do not update the numbers to make it pass."""
    seed = derive_seed(20261202, "stream", "arrivals")
    assert str(seed) == "59445158043270791633745704603545281188"
    assert str(derive_seed(0)) == "221193777707545209892687133454666229887"
    assert str(derive_seed(7, "replication", 3)) == "229690718035413323607289107932080747412"
    s = Stream(seed, "arrivals")
    assert [s.uniform() for _ in range(3)] == [0.7975171635531784, 0.658748210558596, 0.9101563219960226]
    # log and cos come from the platform maths library, so these are held to 12 digits, not bit for bit
    assert [s.exponential(2.0) for _ in range(2)] == pytest.approx([0.88422614080047, 5.81015512151692], rel=1e-12)
    assert [s.normal(10.0, 3.0) for _ in range(2)] == pytest.approx([5.911198030872176, 10.5619682097675], rel=1e-12)
    assert [s.integer(1, 6) for _ in range(8)] == [3, 3, 5, 5, 2, 3, 3, 4]
    assert s.shuffled(list(range(8))) == [5, 4, 2, 1, 7, 6, 3, 0]
    assert s.sample(list("abcdefgh"), 3) == ["a", "d", "h"]
    assert [s.bernoulli(0.5) for _ in range(6)] == [True, False, False, True, False, True]


def test_seed_names_cannot_collide() -> None:
    assert derive_seed(1, "a", "bc") != derive_seed(1, "ab", "c")
    assert derive_seed(1, "a|b") != derive_seed(1, "a", "b")
    assert derive_seed(1, "x") != derive_seed(2, "x")
    assert derive_seed(1, "replication", 1) != derive_seed(1, "replication", 11)
    with pytest.raises(ValueError):
        derive_seed(-1)


def test_one_stream_does_not_shift_another() -> None:
    busy = Simulation(start=T0, duration_seconds=10, seed=5)
    quiet = Simulation(start=T0, duration_seconds=10, seed=5)
    for _ in range(100):
        busy.stream("failures").uniform()
    assert [busy.stream("demand").uniform() for _ in range(5)] == [quiet.stream("demand").uniform() for _ in range(5)]
    assert busy.stream("demand") is busy.stream("demand")
    assert quiet.stream("demand").uniform() != quiet.stream("failures").uniform()


def test_distributions_have_the_right_shape() -> None:
    s = Stream(derive_seed(3, "shape"))
    n = 40_000
    exponential = [s.exponential(4.0) for _ in range(n)]
    assert math.fsum(exponential) / n == pytest.approx(4.0, rel=0.03)
    assert min(exponential) >= 0
    normal = [s.normal(50.0, 5.0) for _ in range(n)]
    mean = math.fsum(normal) / n
    assert mean == pytest.approx(50.0, abs=0.1)
    assert math.sqrt(math.fsum((x - mean) ** 2 for x in normal) / n) == pytest.approx(5.0, rel=0.03)
    faces = [s.integer(1, 6) for _ in range(n)]
    assert set(faces) == {1, 2, 3, 4, 5, 6}
    assert all(faces.count(face) / n == pytest.approx(1 / 6, rel=0.06) for face in range(1, 7))
    assert sum(s.bernoulli(0.3) for _ in range(n)) / n == pytest.approx(0.3, abs=0.01)
    assert all(2.0 <= s.uniform(2.0, 3.0) < 3.0 for _ in range(1000))


def test_shuffle_and_sample_keep_every_item_once() -> None:
    s = Stream(9)
    items = list(range(50))
    assert sorted(s.shuffled(items)) == items
    assert items == list(range(50))  # the input is left alone
    picked = s.sample(items, 10)
    assert len(picked) == len(set(picked)) == 10
    assert s.sample(items, 0) == []


@pytest.mark.parametrize(
    "call",
    [
        lambda s: s.exponential(0),
        lambda s: s.uniform(2, 1),
        lambda s: s.normal(0, -1),
        lambda s: s.integer(5, 4),
        lambda s: s.integer(0, 2**40),
        lambda s: s.bernoulli(1.5),
        lambda s: s.choice([]),
        lambda s: s.sample([1, 2], 3),
    ],
)
def test_bad_arguments_are_refused(call) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError):
        call(Stream(1))


# Event queue -----------------------------------------------------------------


def test_events_come_out_by_time_then_priority_then_order_added() -> None:
    queue = EventQueue()
    fired: list[str] = []
    queue.push(5.0, lambda: fired.append("late"))
    queue.push(2.0, lambda: fired.append("second-added-first"), priority=1)
    queue.push(2.0, lambda: fired.append("second-added-second"), priority=1)
    queue.push(2.0, lambda: fired.append("urgent"), priority=0)
    queue.push(1.0, lambda: fired.append("early"))
    assert len(queue) == 5
    while (event := queue.pop()) is not None:
        event.handler()
    assert fired == ["early", "urgent", "second-added-first", "second-added-second", "late"]


def test_a_cancelled_event_never_fires() -> None:
    queue = EventQueue()
    fired: list[str] = []
    doomed = queue.push(1.0, lambda: fired.append("doomed"))
    queue.push(2.0, lambda: fired.append("kept"))
    doomed.cancel()
    assert len(queue) == 1 and queue.next_time() == 2.0
    while (event := queue.pop()) is not None:
        event.handler()
    assert fired == ["kept"]
    with pytest.raises(ValueError):
        queue.push(float("nan"), lambda: None)
    with pytest.raises(ValueError):
        queue.push(float("inf"), lambda: None)


# Engine ----------------------------------------------------------------------


def test_the_window_is_half_open() -> None:
    sim = Simulation(start=T0, duration_seconds=10.0, seed=1)
    fired: list[float] = []
    sim.at(9.999, lambda: fired.append(sim.now))
    sim.at(10.0, lambda: fired.append(sim.now))  # exactly at the end: outside the run
    sim.at(11.0, lambda: fired.append(sim.now))
    sim.run()
    assert fired == [9.999]
    assert sim.now == 10.0 and sim.events_processed == 1


def test_events_can_schedule_more_events() -> None:
    sim = Simulation(start=T0, duration_seconds=10.0, seed=1)
    ticks: list[float] = []

    def tick() -> None:
        ticks.append(sim.now)
        sim.after(3.0, tick)

    sim.after(0.0, tick)
    sim.run()
    assert ticks == [0.0, 3.0, 6.0, 9.0]
    assert sim.datetime_at(6.0) == T0 + timedelta(seconds=6)


def test_impossible_requests_are_refused() -> None:
    sim = Simulation(start=T0, duration_seconds=10.0, seed=1)
    sim.at(5.0, lambda: None)
    sim.run()
    for bad in (lambda: sim.at(4.0, lambda: None), lambda: sim.after(-1.0, lambda: None)):
        with pytest.raises(SimulationError):
            bad()
    with pytest.raises(SimulationError):
        Simulation(start=T0, duration_seconds=10.0, seed=1).at(float("nan"), lambda: None)
    with pytest.raises(SimulationError):
        Simulation(start=T0, duration_seconds=0, seed=1)
    with pytest.raises(SimulationError):
        Simulation(start=datetime(2027, 1, 1), duration_seconds=1, seed=1)  # no time zone


def test_a_model_that_never_stops_is_stopped() -> None:
    sim = Simulation(start=T0, duration_seconds=10.0, seed=1, max_events=1000)

    def forever() -> None:
        sim.after(0.0, forever)

    sim.after(0.0, forever)
    with pytest.raises(SimulationError, match="1,000 events"):
        sim.run()


def test_steps_do_not_drift() -> None:
    sim = Simulation(start=T0, duration_seconds=1.0, seed=1)
    seen = list(sim.steps(0.1))
    assert len(seen) == 10
    assert all(time == index * 0.1 for index, time in seen)
    assert sim.now == 1.0
    ninety_days = Simulation(start=T0, duration_seconds=90 * 86400.0, seed=1)
    assert sum(1 for _ in ninety_days.steps(60.0)) == 90 * 1440
    with pytest.raises(SimulationError):
        list(sim.steps(0))
