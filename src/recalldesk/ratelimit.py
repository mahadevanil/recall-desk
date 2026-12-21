"""Token bucket per API key. In memory, so it holds per process: use Redis with many replicas."""
import threading
import time
from collections.abc import Callable


class RateLimiter:
    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic):
        self.capacity = per_minute
        self.refill = per_minute / 60
        self.clock = clock
        self.buckets: dict[str, tuple[float, float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        with self.lock:
            now = self.clock()
            level, last = self.buckets.get(key, (float(self.capacity), now))
            level = min(self.capacity, level + (now - last) * self.refill)
            allowed = level >= 1
            self.buckets[key] = (level - allowed, now)
            return allowed
