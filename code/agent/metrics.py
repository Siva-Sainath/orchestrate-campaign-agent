"""Metric rows computed by code from the gated results: the model never types a metric value."""

from __future__ import annotations

from typing import Any

from evidence import Result
from form import ConstraintForm
from task import Task
from verify import meets

UNITS = {"cost_per_outcome": "USD", "net_value": "USD", "max_confirmed_outcomes": "count"}
DIGITS = 2


def _round(value: float | None) -> float | None:
    if value is None:
        return None
    rounded = round(value, DIGITS)
    return int(rounded) if float(rounded).is_integer() else rounded


def stated_values(form: ConstraintForm) -> dict[str, float]:
    return {
        ad: x.amount
        for x in form.limits
        if x.kind == "value_per_outcome" and x.amount is not None
        for ad in x.ad_ids
    }


def primary_value(task: Task, form: ConstraintForm, result: Result) -> float | None:
    """cost per outcome, confirmed outcomes, or (value - incentive) x outcomes - spend."""
    objective = task.request["objective"]
    if not result.outcomes:
        return None if result.outcomes is None or objective == "cost_per_outcome" else 0.0
    if objective == "cost_per_outcome":
        return result.spend / result.outcomes
    if objective == "max_confirmed_outcomes":
        return float(result.outcomes)
    value = stated_values(form).get(result.ad, float(task.request["outcome_value_usd"] or 0))
    incentive = float(task.request["incentive_cost_usd"] or 0)
    return result.outcomes * (value - incentive) - result.spend


def _status(value: Any) -> str:
    return "pending" if value is None else "confirmed"


def metric_rows(task: Task, form: ConstraintForm) -> list[dict[str, Any]]:
    request = task.request
    rows = []
    for result in task.evidence.results(request):
        primary = primary_value(task, form, result)
        rows.append(
            {
                "ad_variant_id": result.ad,
                "scope": {"scope_id": result.scope},
                "spend_usd": _round(result.spend),
                "qualifying_outcomes": result.outcomes,
                "primary": {
                    "name": request["objective"],
                    "value": _round(primary),
                    "unit": UNITS[request["objective"]],
                    "status": "pending"
                    if result.outcomes is None
                    else ("unavailable" if primary is None else "confirmed"),
                },
                "secondary": {
                    "name": request["secondary_metric"],
                    "value": _round(result.secondary),
                    "unit": "percent",
                    "status": _status(result.secondary),
                    "operator": request["secondary_operator"],
                    "limit": _round(float(request["secondary_limit_pct"])),
                    "meets_limit": meets(request, result.secondary),
                },
            }
        )
    return rows
