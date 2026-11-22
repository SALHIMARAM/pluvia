"""In-memory limiter for failed login attempts (per process, resets when the API restarts)."""
import math
import os
import threading
import time
from collections import deque

import config  # noqa: F401  (loads the .env file before the settings below are read)


class FailureLimiter:
    """Blocks an (ip, email) pair after too many failures, and an ip after too many failures overall."""

    MAX_KEYS = 10_000

    def __init__(self, max_per_pair=5, max_per_ip=20, window_seconds=900, clock=time.monotonic):
        self.max_per_pair = max_per_pair
        self.max_per_ip = max_per_ip
        self.window = window_seconds
        self.clock = clock
        self._pairs = {}
        self._ips = {}
        self._lock = threading.Lock()

    def _recent(self, table, key, now):
        """Return the failures still inside the window (and forget the old ones)."""
        dq = table.get(key)
        if dq is None:
            return None
        while dq and now - dq[0] >= self.window:
            dq.popleft()
        if not dq:
            del table[key]
            return None
        return dq

    def _wait(self, dq, limit, now):
        if dq is not None and len(dq) >= limit:
            return max(1, math.ceil(self.window - (now - dq[0])))
        return 0

    def blocked(self, ip, email):
        """Seconds to wait before the next attempt, or 0 when the attempt is allowed."""
        with self._lock:
            now = self.clock()
            pair = self._recent(self._pairs, (ip, email), now)
            by_ip = self._recent(self._ips, ip, now)
            return max(self._wait(pair, self.max_per_pair, now),
                       self._wait(by_ip, self.max_per_ip, now))

    def record_failure(self, ip, email):
        with self._lock:
            now = self.clock()
            if len(self._pairs) > self.MAX_KEYS or len(self._ips) > self.MAX_KEYS:
                self._purge(now)  # keeps the memory bounded
            self._pairs.setdefault((ip, email), deque()).append(now)
            self._ips.setdefault(ip, deque()).append(now)

    def reset(self, ip, email):
        """A successful login clears the pair counter. The ip counter is kept on purpose."""
        with self._lock:
            self._pairs.pop((ip, email), None)

    def clear(self):
        with self._lock:
            self._pairs.clear()
            self._ips.clear()

    def _purge(self, now):
        for table in (self._pairs, self._ips):
            for key in list(table):
                self._recent(table, key, now)


login_limiter = FailureLimiter(
    max_per_pair=int(os.getenv("LOGIN_MAX_FAILURES", "5")),
    max_per_ip=int(os.getenv("LOGIN_IP_MAX_FAILURES", "20")),
    window_seconds=int(os.getenv("LOGIN_WINDOW_MINUTES", "15")) * 60,
)