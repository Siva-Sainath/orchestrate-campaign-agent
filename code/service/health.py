"""Liveness and readiness. Readiness checks what a plan call needs, without calling a model."""

from __future__ import annotations

import os
from pathlib import Path

from budget import CAPS, Meter


def readiness(dataset: Path, meter: Meter, traces: Path) -> dict[str, bool]:
    """Each check by name. The key is checked for presence only; its value is never read out."""
    bucket, _ = meter.spent()
    return {
        "dataset_readable": (dataset / "marketing_requests.csv").is_file(),
        "api_key_set": bool(os.environ.get("OPENAI_API_KEY")),
        "spend_left": bucket < CAPS[meter.bucket].bucket,
        "traces_writable": traces.is_dir() and os.access(traces, os.W_OK),
    }


def spend_gauges(meter: Meter) -> dict[str, float]:
    bucket, _ = meter.spent()
    return {
        "agent_spend_usd": bucket,
        "agent_spend_cap_usd": CAPS[meter.bucket].bucket,
    }
