"""Seeded random streams.

Everything random in a run comes from a ``Stream``. Each stream is built only on
``random.Random.random()``: for a given integer seed that sequence is the one part of
Python's random module documented not to change between versions. Every distribution
here is derived from it by a formula written in this file, so the numbers a seed
produces are under this project's control. ``tests/test_rng_events_engine.py`` holds
known values and fails loudly if the sequence ever changes.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Sequence
from typing import TypeVar

T = TypeVar("T")

_MAX_INTEGER_SPAN = 2**32  # floor(u * span) is unbiased enough only while span is far below 2**53


def derive_seed(root: int, *names: str | int) -> int:
    """A child seed from a root seed and a path of names.

    Each part is length-prefixed, so ("a", "bc") and ("ab", "c") can never collide. A name is
    used as its text, so the number 1 and the text "1" are the same name.
    """
    if root < 0:
        raise ValueError("a seed must be zero or greater")
    parts = [str(root), *[str(name) for name in names]]
    text = "".join(f"{len(part)}:{part}" for part in parts)
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:16], "big")


class Stream:
    """One named, independent source of randomness.

    A model asks the simulation for a stream per purpose ("arrivals", "failures"), so
    adding a draw to one purpose never shifts the numbers another purpose gets.
    """

    def __init__(self, seed: int, name: str = "") -> None:
        if seed < 0:
            raise ValueError("a seed must be zero or greater")  # random.Random would treat -7 as 7
        self.seed = seed
        self.name = name
        self._random = random.Random(seed)

    def _unit(self) -> float:
        return self._random.random()  # in [0, 1)

    def uniform(self, low: float = 0.0, high: float = 1.0) -> float:
        """From low up to high. Rounding can return exactly high on the very largest draw."""
        if not low <= high:
            raise ValueError("low must not be greater than high")
        return low + (high - low) * self._unit()

    def exponential(self, mean: float) -> float:
        if not mean > 0:
            raise ValueError("mean must be greater than 0")
        return -mean * math.log(1.0 - self._unit())  # 1 - u is in (0, 1], so the log is defined

    def normal(self, mean: float, sd: float) -> float:
        """Box-Muller, using two draws and keeping one value so the stream holds no hidden state."""
        if sd < 0:
            raise ValueError("sd must not be negative")
        first = 1.0 - self._unit()
        second = self._unit()
        return mean + sd * math.sqrt(-2.0 * math.log(first)) * math.cos(2.0 * math.pi * second)

    def integer(self, low: int, high: int) -> int:
        """A whole number from low to high, both included."""
        span = high - low + 1
        if span < 1:
            raise ValueError("low must not be greater than high")
        if span > _MAX_INTEGER_SPAN:
            raise ValueError("the range is too wide for an even draw")
        return low + min(int(self._unit() * span), span - 1)

    def bernoulli(self, probability: float) -> bool:
        if not 0.0 <= probability <= 1.0:
            raise ValueError("probability must be between 0 and 1")
        return self._unit() < probability

    def choice(self, items: Sequence[T]) -> T:
        if not items:
            raise ValueError("cannot choose from nothing")
        return items[self.integer(0, len(items) - 1)]

    def shuffled(self, items: Sequence[T]) -> list[T]:
        """A new list in random order (Fisher-Yates)."""
        out = list(items)
        for i in range(len(out) - 1, 0, -1):
            j = self.integer(0, i)
            out[i], out[j] = out[j], out[i]
        return out

    def sample(self, items: Sequence[T], count: int) -> list[T]:
        """``count`` different items, in random order."""
        if not 0 <= count <= len(items):
            raise ValueError("count must be between 0 and the number of items")
        pool = list(items)
        for i in range(count):
            j = self.integer(i, len(pool) - 1)
            pool[i], pool[j] = pool[j], pool[i]
        return pool[:count]
