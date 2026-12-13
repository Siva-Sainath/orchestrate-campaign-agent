"""Per-caller rate limit: a token bucket for each caller key, safe across threads."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class Limiter:
    """Each caller may make `burst` calls at once, refilled at `per_minute` calls a minute."""

    per_minute: float
    burst: float
    clock: Callable[[], float] = time.monotonic
    _tokens: dict[str, tuple[float, float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def allow(self, caller: str) -> tuple[bool, float]:
        """Take one token. Returns (allowed, seconds until the next token if refused)."""
        now = self.clock()
        rate = self.per_minute / 60
        with self._lock:
            tokens, last = self._tokens.get(caller, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * rate)
            if tokens >= 1:
                self._tokens[caller] = (tokens - 1, now)
                return True, 0.0
            self._tokens[caller] = (tokens, now)
            return False, (1 - tokens) / rate
