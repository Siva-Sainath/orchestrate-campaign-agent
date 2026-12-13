"""Counters and timings for monitoring, written in the Prometheus text format."""

from __future__ import annotations

import threading
from collections import Counter
from dataclasses import dataclass, field


@dataclass
class Metrics:
    counts: Counter[tuple[str, str]] = field(default_factory=Counter)
    seconds: dict[str, float] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def count(self, name: str, label: str = "") -> None:
        with self._lock:
            self.counts[name, label] += 1

    def time(self, name: str, seconds: float) -> None:
        with self._lock:
            self.seconds[name] = self.seconds.get(name, 0.0) + seconds
            self.counts[f"{name}_count", ""] += 1

    def text(self, gauges: dict[str, float]) -> str:
        """Every counter, timing and gauge, one sample per line."""
        with self._lock:
            lines = [
                f'{name}{{outcome="{label}"}} {value}' if label else f"{name} {value}"
                for (name, label), value in sorted(self.counts.items())
            ]
            lines += [f"{name}_seconds_total {value:.3f}" for name, value in self.seconds.items()]
        lines += [f"{name} {value:.4f}" for name, value in sorted(gauges.items())]
        return "\n".join(lines) + "\n"
