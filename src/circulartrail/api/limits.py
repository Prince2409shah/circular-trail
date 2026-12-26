"""Keeps one visitor, or one runaway page, from using up the day's free model calls."""

import threading
import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    """At most `allowed` requests per visitor in any window of `seconds`.

    Kept in memory: enough for one server process, and forgotten when it restarts.
    """

    def __init__(
        self, allowed: int, seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._allowed = allowed
        self._seconds = seconds
        self._clock = clock
        self._seen: dict[str, deque[float]] = {}
        self._lock = threading.Lock()  # requests run in several threads

    def wait(self, visitor: str) -> float:
        """0 if the request may go ahead (and is counted), else the seconds to wait."""
        now = self._clock()
        with self._lock:
            for name in [n for n, t in self._seen.items() if t[-1] <= now - self._seconds]:
                del self._seen[name]  # so that the list of visitors cannot grow for ever
            times = self._seen.setdefault(visitor, deque())
            while times and times[0] <= now - self._seconds:
                times.popleft()
            if len(times) >= self._allowed:
                return times[0] + self._seconds - now
            times.append(now)
            return 0.0
