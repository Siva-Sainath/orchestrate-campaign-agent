"""The row the writer is about to write, as typed models (F5). A misfit row is refused."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr, ValidationError


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Scope(_Strict):
    scope_id: StrictStr


class Line(_Strict):
    ad_variant_id: StrictStr
    scope: Scope
    allocation_usd: StrictInt


class Primary(_Strict):
    name: StrictStr
    value: float | None
    unit: StrictStr
    status: StrictStr


class Secondary(Primary):
    operator: StrictStr
    limit: float
    meets_limit: StrictBool | None
    numerator: int | None = None
    denominator: int | None = None


class Metric(_Strict):
    ad_variant_id: StrictStr
    scope: Scope
    primary: Primary
    secondary: Secondary
    spend_usd: float | None = None  # filled by agent/metrics.py from the gated report
    qualifying_outcomes: int | None = None


class Recommendation(_Strict):
    ad_variant_id: StrictStr | None
    element: StrictStr
    proposed_change: StrictStr
    reference: StrictStr | None = None
    source_id: StrictStr | None = None
    reason: StrictStr | None = None


class Comparison(_Strict):
    status: StrictStr
    comparison_id: StrictStr | None
    arms: list[StrictStr]
    varied: list[StrictStr]
    held_fixed: list[StrictStr]
    finding: StrictStr | None = None
    decision_rule: StrictStr | None = None
    estimated_cost_usd: float | None = None
    available_for_test_usd: float | None = None
    fits_budget: StrictBool | None = None
    fits_deadline: StrictBool | None = None


class Evidence(_Strict):
    source_id: StrictStr
    detail: StrictStr


SHAPES: dict[str, type[BaseModel]] = {
    "allocations_json": Line,
    "decision_metrics_json": Metric,
    "creative_recommendations_json": Recommendation,
    "comparisons_json": Comparison,
    "evidence_refs_json": Evidence,
}


def problems(row: dict[str, str]) -> list[str]:
    """Where the row does not have the typed shape, or the test fields contradict each other."""
    found = []
    for column, shape in SHAPES.items():
        try:
            cells: Any = json.loads(row[column])
        except json.JSONDecodeError:
            found.append(f"shape: {column} is not JSON")
            continue
        if not isinstance(cells, list):
            found.append(f"shape: {column} is not an array")
            continue
        for cell in cells:
            try:
                shape.model_validate(cell)
            except ValidationError as error:
                found.append(f"shape: {column}: {error.errors()[0]['msg']}")
                break
    for cell in json.loads(row["comparisons_json"]):
        cost = cell.get("estimated_cost_usd")
        if cost is None and (
            cell.get("fits_budget") is not None or "available_for_test_usd" in cell
        ):
            found.append("shape: a test with no cost cannot say whether it fits the budget")
    return found


def key_sets(rows: list[dict[str, str]]) -> dict[str, set[str]]:
    """Every object key used in each JSON column, for diffing a run against the worked samples."""
    found: dict[str, set[str]] = {c: set() for c in SHAPES}
    for row in rows:
        for column in SHAPES:
            for cell in json.loads(row[column]):
                found[column] |= set(cell)
                for nested in ("primary", "secondary", "scope"):
                    if isinstance(cell.get(nested), dict):
                        found[column] |= {f"{nested}.{k}" for k in cell[nested]}
    return found
