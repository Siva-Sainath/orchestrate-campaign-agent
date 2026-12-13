"""Metric rows computed by code from the gated results: the model never types a metric value."""

from __future__ import annotations

from fractions import Fraction
from math import floor
from typing import Any

from evidence import Result
from form import ConstraintForm
from task import Task
from verify import meets

UNITS = {"cost_per_outcome": "USD", "net_value": "USD", "max_confirmed_outcomes": "count"}
DIGITS = 2  # picked by hand: money and rates are shown to two decimals, as in the worked samples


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


def projection(task: Task, form: ConstraintForm, result: Result) -> dict[str, Any] | None:
    """A forecast computed by code: the price (a stated block price, else the whole budget) times
    historical outcomes per historical ad dollar, rounded down to whole outcomes. None when
    the history has no spend or no settled outcomes."""
    if not result.outcomes or not result.spend:
        return None
    prices = [
        x.amount
        for x in form.limits
        if x.kind == "block_price" and x.amount is not None and x.covers(result.ad, result.scope)
    ]
    price = float(floor(min(prices))) if prices else float(task.request["budget_usd"])
    count = floor(Fraction(str(price)) * result.outcomes / Fraction(str(result.spend)))
    objective = task.request["objective"]
    if objective == "net_value":
        value = stated_values(form).get(result.ad, float(task.request["outcome_value_usd"] or 0))
        incentive = float(task.request["incentive_cost_usd"] or 0)
        primary: float | None = count * (value - incentive) - price
    elif objective == "cost_per_outcome":
        primary = price / count if count else None
    else:
        primary = float(count)
    return {"price_usd": price, "projected_outcomes": count, "primary_value": _round(primary)}


def _status(value: Any) -> str:
    return "pending" if value is None else "confirmed"


def metric_rows(
    task: Task, form: ConstraintForm, projected: set[tuple[str, str]] | None = None
) -> list[dict[str, Any]]:
    """`projected` names the ad and placement pairs the agent judged to be a forecast request:
    their primary value comes from `projection` and carries status projected."""
    request = task.request
    rows = []
    for result in task.evidence.results(request):
        primary = primary_value(task, form, result)
        forecast = (
            projection(task, form, result)
            if projected and (result.ad, result.scope) in projected
            else None
        )
        rows.append(
            {
                "ad_variant_id": result.ad,
                "scope": {"scope_id": result.scope},
                "spend_usd": _round(forecast["price_usd"]) if forecast else _round(result.spend),
                "qualifying_outcomes": forecast["projected_outcomes"]
                if forecast
                else result.outcomes,
                "primary": {
                    "name": request["objective"],
                    "value": forecast["primary_value"] if forecast else _round(primary),
                    "unit": UNITS[request["objective"]],
                    "status": "projected"
                    if forecast
                    else "pending"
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
