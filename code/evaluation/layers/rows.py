"""Small readers for plan rows, shared by the layers."""

from __future__ import annotations

import json

NOT_DECIDED = "Not decided"  # rows from runs before the agent wrote every plan

Money = dict[tuple[str, str], float]


def funded(row: dict[str, str]) -> Money:
    money: Money = {}
    for a in json.loads(row["allocations_json"]):
        key = (a["ad_variant_id"], a["scope"]["scope_id"])
        money[key] = money.get(key, 0.0) + float(a["allocation_usd"])
    return money


def decided(row: dict[str, str]) -> bool:
    return not row["rationale"].startswith(NOT_DECIDED)


def cited(row: dict[str, str]) -> set[str]:
    refs = {e["source_id"] for e in json.loads(row["evidence_refs_json"])}
    tests = {c.get("comparison_id") for c in json.loads(row["comparisons_json"])}
    return refs | {t for t in tests if t}
