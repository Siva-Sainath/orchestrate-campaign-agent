"""L0: the row obeys the output contract."""

from __future__ import annotations

import json
from typing import Any

from plan import COLUMNS

REQUIRED = {
    "allocations_json": ("ad_variant_id", "scope", "allocation_usd"),
    "decision_metrics_json": ("ad_variant_id", "scope", "primary"),
    "creative_recommendations_json": ("element", "proposed_change"),
    "comparisons_json": ("status", "arms", "varied", "held_fixed"),
    "evidence_refs_json": ("source_id", "detail"),
}
METRIC = ("name", "value", "unit", "status")


def _items(column: str, text: str) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return [], [f"{column}: not JSON"]
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        return [], [f"{column}: not an array of objects"]
    missing = [k for v in value for k in REQUIRED[column] if k not in v]
    return value, [f"{column}: missing {k}" for k in sorted(set(missing))]


def _metric_problems(metrics: list[dict[str, Any]]) -> list[str]:
    found = []
    for m in metrics:
        blocks = [m[k] for k in ("primary", "secondary") if k in m]
        found += [f"metrics: missing {k}" for b in blocks for k in METRIC if k not in b]
    return found


def problems(row: dict[str, str]) -> list[str]:
    missing = [c for c in COLUMNS if c not in row]
    if missing:
        return [f"missing column {c}" for c in missing]
    found = []
    parsed = {}
    for column in REQUIRED:
        parsed[column], bad = _items(column, row[column])
        found += bad
    try:
        float(row["unallocated_budget_usd"])
    except ValueError:
        found.append("unallocated_budget_usd: not a number")
    if not found:
        if any("scope_id" not in a["scope"] for a in parsed["allocations_json"]):
            found.append("allocations_json: scope has no scope_id")
        found += _metric_problems(parsed["decision_metrics_json"])
    return found
