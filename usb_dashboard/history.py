"""Recent values of the machine's figures (CPU, GPU, RAM, network), for the graphs.

A graph needs the past, but a widget is only updated while its page is on screen:
a graph that recorded its own values would have holes whenever the user looks at
another page. So the values are recorded by the metrics service (see metrics.py),
which samples whatever page is shown, and the graph widgets read them through the
REST API (metrics_api.py).

This module only holds the storage and the rate arithmetic, so that they can be
tested on any machine with a fake clock.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

SAMPLE_SECONDS = 2.0  # one value per metric every two seconds
KEEP_SECONDS = 3600  # an hour of history: the longest a graph can show
# The figures a graph can show. Percentages for the first three, bytes per second
# for the network.
METRICS = ("cpu", "gpu", "ram", "net_down", "net_up")


class History:
    """Timestamped values per metric, the oldest dropped after KEEP_SECONDS.

    Safe to use from two threads (the sampler writes, the API thread reads):
    each read takes a copy under a lock.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        # Bounded deques: even if the clock misbehaved, memory use stays capped.
        # An hour of samples, plus a margin for the jitter of a thread that does not
        # wake up at exactly the same interval every time.
        size = int(KEEP_SECONDS / SAMPLE_SECONDS) + 10
        self._values: dict[str, deque[tuple[float, float]]] = {
            metric: deque(maxlen=size) for metric in METRICS}

    def record(self, metric: str, value: float) -> None:
        """Add a value, stamped with the current time."""
        with self._lock:
            self._values[metric].append((self._clock(), value))

    def series(self, metric: str, seconds: float) -> list[float]:
        """The values of the last `seconds`, oldest first."""
        # Filter on the timestamp, not on a count of samples: if a sample was missed
        # (a sensor failed), "the last 10 minutes" must still mean ten minutes.
        cutoff = self._clock() - seconds
        with self._lock:
            return [value for stamp, value in self._values[metric] if stamp >= cutoff]

    def clear(self) -> None:
        """Forget everything (used by the tests)."""
        with self._lock:
            for values in self._values.values():
                values.clear()


class RateMeter:
    """Turns an ever-growing byte counter into bytes per second.

    The first reading only sets the reference and gives None: a rate needs two
    readings.
    """

    def __init__(self, counter: Callable[[], float],
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._counter, self._clock = counter, clock
        self._last: tuple[float, float] | None = None

    def __call__(self) -> float | None:
        now, total = self._clock(), self._counter()
        # Swap in the new reading and keep the old one in the same step, so that the
        # reference moves forward even when this call has no rate to return.
        last, self._last = self._last, (now, total)
        if last is None:
            return None
        # Never divide by zero, and never report a negative rate (counters can be
        # reset, for instance when a network adapter is disabled and enabled).
        return max(0.0, (total - last[1]) / max(now - last[0], 1e-3))
