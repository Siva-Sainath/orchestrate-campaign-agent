"""The plan every design hands back, its JSON shape, and how it becomes one CSV row."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

COLUMNS = (
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
)
NOT_DECIDED = "Not decided"


def _object(**properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _array(items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


TEXT = {"type": "string"}
MAYBE_TEXT = {"type": ["string", "null"]}
MAYBE_NUMBER = {"type": ["number", "null"]}
MAYBE_FLAG = {"type": ["boolean", "null"]}
STATUS = {
    "type": "string",
    "enum": ["confirmed", "pending", "unavailable", "partial_window", "projected"],
}
SCOPE = _object(scope_id=TEXT)
PRIMARY = _object(name=TEXT, value=MAYBE_NUMBER, unit=TEXT, status=STATUS)
SECONDARY = _object(
    name=TEXT,
    value=MAYBE_NUMBER,
    unit=TEXT,
    status=STATUS,
    operator=TEXT,
    limit={"type": "number"},
    meets_limit=MAYBE_FLAG,
)
PLAN_SCHEMA = _object(
    allocations=_array(_object(ad_variant_id=TEXT, scope=SCOPE, allocation_usd={"type": "number"})),
    unallocated_budget_usd={"type": "number"},
    decision_metrics=_array(
        _object(ad_variant_id=TEXT, scope=SCOPE, primary=PRIMARY, secondary=SECONDARY)
    ),
    comparisons=_array(
        _object(
            status={"type": "string", "enum": ["analyzed", "proposed"]},
            comparison_id=MAYBE_TEXT,
            arms=_array(TEXT),
            varied=_array(TEXT),
            held_fixed=_array(TEXT),
            finding=MAYBE_TEXT,
            decision_rule=MAYBE_TEXT,
            estimated_cost_usd=MAYBE_NUMBER,
            available_for_test_usd=MAYBE_NUMBER,
            fits_budget=MAYBE_FLAG,
            fits_deadline=MAYBE_FLAG,
        )
    ),
    creative_recommendations=_array(
        _object(
            ad_variant_id=MAYBE_TEXT,
            element=TEXT,
            proposed_change=TEXT,
            reference=MAYBE_TEXT,
            source_id=MAYBE_TEXT,
        )
    ),
    evidence=_array(_object(source_id=TEXT, detail=TEXT)),
    rationale=TEXT,
)
KEEP_NULL = ("comparison_id", "ad_variant_id")


def _compact(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in i.items() if v is not None or k in KEEP_NULL} for i in items]


def _dump(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"))


def _dollars(value: float) -> float:
    """135.0 is written 135, as in the samples; a fraction is left for the verifier to reject."""
    return int(value) if float(value).is_integer() else value


def to_row(case_id: str, raw: dict[str, Any]) -> dict[str, str]:
    """Rows are written exactly as the model decided; nothing is filled in or corrected."""
    return {
        "case_id": case_id,
        "allocations_json": _dump(
            [{**a, "allocation_usd": _dollars(a["allocation_usd"])} for a in raw["allocations"]]
        ),
        "unallocated_budget_usd": str(_dollars(raw["unallocated_budget_usd"])),
        "decision_metrics_json": _dump(raw["decision_metrics"]),
        "creative_recommendations_json": _dump(_compact(raw["creative_recommendations"])),
        "comparisons_json": _dump(_compact(raw["comparisons"])),
        "evidence_refs_json": _dump(raw["evidence"]),
        "rationale": str(raw["rationale"]),
    }


def not_decided(case_id: str, budget_usd: float, violations: list[str]) -> dict[str, str]:
    """The visible result of a design that could not produce a legal plan: nothing is spent."""
    reasons = "; ".join(violations)
    empty = {
        "allocations": [],
        "unallocated_budget_usd": budget_usd,
        "decision_metrics": [],
        "comparisons": [],
        "creative_recommendations": [],
        "evidence": [],
        "rationale": f"{NOT_DECIDED}: no plan passed verification after one repair. {reasons}",
    }
    return to_row(case_id, empty)


def write(plans: dict[str, dict[str, str]], output: Path) -> None:
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(plans.values())


def shape_problems(value: Any, schema: dict[str, Any] = PLAN_SCHEMA, at: str = "plan") -> list[str]:
    """Where a plan written outside structured output does not have the required shape."""
    wanted = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    kinds: dict[str, tuple[type, ...]] = {
        "object": (dict,),
        "array": (list,),
        "string": (str,),
        "number": (int, float),
        "boolean": (bool,),
        "null": (type(None),),
    }
    if not isinstance(value, tuple(t for w in wanted for t in kinds[w])):
        return [f"{at}: expected {' or '.join(wanted)}"]
    if isinstance(value, dict):
        missing = [f"{at}.{k}: missing" for k in schema["required"] if k not in value]
        inner = schema["properties"].items()
        return missing + [
            p for k, s in inner if k in value for p in shape_problems(value[k], s, f"{at}.{k}")
        ]
    if isinstance(value, list):
        return [
            p for i, v in enumerate(value) for p in shape_problems(v, schema["items"], f"{at}[{i}]")
        ]
    return []
