"""Compare plans with the worked samples, and keep a hidden part honest."""

from __future__ import annotations

import hashlib
import json
import math

ALREADY_SEEN = {"case_01", "case_02"}
HELD_BACK = 12
HELD_WITH_AB = 3
Z_95 = 1.96
TARGET_PASS_RATE = 0.8
MAX_DEV_HELD_GAP = 0.15


def held_out(samples: dict[str, dict[str, str]]) -> set[str]:
    """A fixed, repeatable hidden set, with A/B cases on both sides."""

    def order(case_id: str) -> str:
        return hashlib.sha256(case_id.encode()).hexdigest()

    free = sorted(set(samples) - ALREADY_SEEN, key=order)
    with_ab = [c for c in free if samples[c]["comparisons_json"] != "[]"]
    without = [c for c in free if c not in with_ab]
    return set(with_ab[:HELD_WITH_AB] + without[: HELD_BACK - HELD_WITH_AB])


def _funded(row: dict[str, str]) -> dict[tuple[str, str], float]:
    return {
        (a["ad_variant_id"], a["scope"]["scope_id"]): float(a["allocation_usd"])
        for a in json.loads(row["allocations_json"])
    }


def _verdicts(row: dict[str, str]) -> dict[tuple[str, str], bool | None]:
    return {
        (m["ad_variant_id"], m["scope"]["scope_id"]): m["secondary"]["meets_limit"]
        for m in json.loads(row["decision_metrics_json"])
        if "secondary" in m
    }


def _comparisons(row: dict[str, str]) -> set[str]:
    return {
        c["comparison_id"] for c in json.loads(row["comparisons_json"]) if c.get("comparison_id")
    }


def compare(got: dict[str, str], want: dict[str, str]) -> dict[str, bool]:
    verdicts = _verdicts(got)
    return {
        "same_ads": set(_funded(got)) == set(_funded(want)),
        "same_amounts": _funded(got) == _funded(want),
        "same_unallocated": float(got["unallocated_budget_usd"])
        == float(want["unallocated_budget_usd"]),
        "limit_verdicts": all(verdicts.get(k, "missing") == v for k, v in _verdicts(want).items()),
        "same_comparisons": _comparisons(got) == _comparisons(want),
    }


def wilson(passed: int, total: int) -> tuple[float, float]:
    """95% range for a pass rate; wide when there are few cases."""
    if total == 0:
        return (0.0, 1.0)
    z, p = Z_95, passed / total
    base = 1 + z * z / total
    mid = (p + z * z / (2 * total)) / base
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / base
    return (max(0.0, mid - half), min(1.0, mid + half))


def diagnose(dev: tuple[int, int], held: tuple[int, int]) -> str:
    dev_rate = dev[0] / max(dev[1], 1)
    held_rate = held[0] / max(held[1], 1)
    if dev_rate < TARGET_PASS_RATE:
        return "UNDERFIT: weak even on the cases we tune on"
    if dev_rate - held_rate > MAX_DEV_HELD_GAP:
        return "OVERFIT SUSPECT: hidden cases are much worse than tuned cases"
    return "no sign of over or underfitting at this sample size"
