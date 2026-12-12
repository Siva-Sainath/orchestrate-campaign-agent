"""Turn one case's gated results and stated limits into solver options, and solve."""

from __future__ import annotations

from math import floor

from evidence import Result
from form import ConstraintForm, FormLimit
from rules import current_limit
from solver import Group, Key, Option, solve
from task import Task
from verify import meets


def stated_values(form: ConstraintForm) -> dict[str, float]:
    return {
        ad: limit.amount
        for limit in form.limits
        if limit.kind == "value_per_outcome" and limit.amount is not None
        for ad in limit.ad_ids
    }


def _amounts(form: ConstraintForm, kind: str, result: Result) -> list[float]:
    return [
        x.amount
        for x in form.limits
        if x.kind == kind and x.amount is not None and x.covers(result.ad, result.scope)
    ]


def _block(form: ConstraintForm, result: Result) -> int | None:
    prices = _amounts(form, "block_price", result)
    return floor(min(prices)) if prices else None


def _gain(task: Task, form: ConstraintForm, result: Result) -> float:
    """Goal value of one dollar; a block counts whole outcomes only."""
    block = _block(form, result)
    rate = (result.outcomes or 0) / result.spend
    outcomes = floor(block * rate) if block else rate
    money = block or 1
    if task.request["objective"] != "net_value":
        return outcomes / money
    value = stated_values(form).get(result.ad, float(task.request["outcome_value_usd"] or 0))
    incentive = float(task.request["incentive_cost_usd"] or 0)
    return (outcomes * (value - incentive) - money) / money


def _option(task: Task, form: ConstraintForm, result: Result) -> Option | None:
    """None unless the placement is proven to pass, delivered outcomes and is open."""
    if meets(task.request, result.secondary) is not True or not result.outcomes:
        return None
    if any(x.kind == "exclude" and x.covers(result.ad, result.scope) for x in form.limits):
        return None
    scope = task.case.scopes[result.scope]
    limit = current_limit(scope.limits.get(result.ad, ()), task.case.as_of)
    if limit and limit.remaining_capacity == 0:
        return None
    caps = _amounts(form, "placement_cap", result) + ([limit.max_cents / 100] if limit else [])
    cap = floor(min(caps)) if caps else None
    key = (result.ad, result.scope)
    return Option(key, _gain(task, form, result), cap, _block(form, result))


def _groups(task: Task, form: ConstraintForm, keys: list[Key]) -> list[Group]:
    groups = [
        Group(frozenset(k for k in keys if k[1] == name), dollars=scope.cap_cents // 100)
        for name, scope in task.case.scopes.items()
        if scope.cap_cents is not None
    ]
    shared: list[FormLimit] = [x for x in form.limits if x.amount is not None]
    for limit in shared:
        members = frozenset(k for k in keys if limit.covers(*k))
        if limit.kind == "shared_cap":
            groups.append(Group(members, dollars=floor(limit.amount or 0)))
        if limit.kind == "max_placements":
            groups.append(Group(members, count=int(limit.amount or 0)))
    return groups


def allot(task: Task, form: ConstraintForm) -> dict[Key, int]:
    results = sorted(
        (r for r in task.evidence.results(task.request) if r.spend),
        key=lambda r: (-(r.outcomes or 0) / r.spend, -(r.outcomes or 0), r.ad, r.scope),
    )
    options = [o for o in (_option(task, form, r) for r in results) if o]
    budget = task.case.budget_cents // 100
    return solve(options, _groups(task, form, [o.key for o in options]), budget)
