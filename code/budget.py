"""Every paid model call goes through here so spend can never pass its cap."""

from __future__ import annotations

import fcntl
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PER_MILLION = 1_000_000
CHARS_PER_TOKEN = 3
LONG_CONTEXT_TOKENS = 272_000
LEDGER = Path(__file__).with_name("spend.jsonl")


@dataclass(frozen=True)
class Price:
    input: float
    cached: float
    output: float


PRICES = {
    "gpt-6-luna": Price(0.10, 0.01, 0.50),
    "gpt-6.1-terra": Price(1.00, 0.05, 5.00),
    "gpt-6.2-sol": Price(2.00, 0.10, 10.00),
    "gpt-6.3-astra": Price(8.00, 0.40, 40.00),
}


@dataclass(frozen=True)
class Caps:
    bucket: float
    experiment: float


CAPS = {"bakeoff": Caps(10.0, 3.0), "final": Caps(65.0, 65.0)}


class BudgetExceededError(RuntimeError):
    pass


@dataclass(frozen=True)
class Meter:
    bucket: str
    experiment: str
    ledger: Path = LEDGER

    def spent(self) -> tuple[float, float]:
        """Dollars used by this bucket and by this experiment."""
        if not self.ledger.exists():
            return 0.0, 0.0
        rows = [json.loads(line) for line in self.ledger.read_text().splitlines()]
        mine = [r for r in rows if r["bucket"] == self.bucket]
        return (
            sum(r["usd"] for r in mine),
            sum(r["usd"] for r in mine if r["experiment"] == self.experiment),
        )

    def create(self, client: Any, request: dict[str, Any]) -> Any:
        """Reserve the worst case, make the call, then record what it really cost."""
        price = PRICES[request["model"]]
        worst = _worst_case(price, request)
        self._reserve(worst)
        response = client.responses.create(**request)
        usage = response.usage
        cached = usage.input_tokens_details.cached_tokens
        actual = (
            (usage.input_tokens - cached) * price.input
            + cached * price.cached
            + usage.output_tokens * price.output
        ) / PER_MILLION
        with self.ledger.with_suffix(".lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._write(actual - worst, {"in": usage.input_tokens, "out": usage.output_tokens})
        return response

    def _reserve(self, worst: float) -> None:
        caps = CAPS[self.bucket]
        with self.ledger.with_suffix(".lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            bucket, experiment = self.spent()
            if bucket + worst > caps.bucket or experiment + worst > caps.experiment:
                raise BudgetExceededError(
                    f"{self.bucket} ${bucket:.2f}/{caps.bucket:.2f}, "
                    f"{self.experiment} ${experiment:.2f}/{caps.experiment:.2f}"
                )
            self._write(worst, {})

    def _write(self, usd: float, extra: dict[str, int]) -> None:
        row = {"at": time.time(), "bucket": self.bucket, "experiment": self.experiment}
        with self.ledger.open("a") as handle:
            handle.write(json.dumps({**row, "usd": usd, **extra}) + "\n")


def _worst_case(price: Price, request: dict[str, Any]) -> float:
    input_tokens = len(json.dumps(request, default=str)) // CHARS_PER_TOKEN
    if input_tokens > LONG_CONTEXT_TOKENS:
        raise BudgetExceededError("request is large enough for long-context pricing")
    output_tokens: int = request["max_output_tokens"]
    return (input_tokens * price.input + output_tokens * price.output) / PER_MILLION
