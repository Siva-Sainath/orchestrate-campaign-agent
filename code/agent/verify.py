"""Check a model's plan against recorded evidence and the limits the request states.

Code only verifies here. It never fills in, corrects or replaces a plan.
"""

from __future__ import annotations

from typing import Any

from data import parse_plan
from evidence import Result
from form import ConstraintForm, FormLimit
from plan import to_row
from rules import Plan, check
from task import Task

Pairs = dict[tuple[str, str], int]


def meets(request: dict[str, str], rate: float | None) -> bool | None:
    if rate is None:
        return None
    limit = float(request["secondary_limit_pct"])
    return rate <= limit if request["secondary_operator"] == "<=" else rate >= limit


def unproven(task: Task, funded: Pairs, results: list[Result]) -> list[str]:
    passing = {(r.ad, r.scope) for r in results if meets(task.request, r.secondary)}
    return [
        f"limit: {ad} in {scope} is not proven to pass the second limit"
        for ad, scope in sorted(set(funded) - passing)
    ]


def _usd(cents: float) -> str:
    return f"${cents / 100:g}"


def _broken(limit: FormLimit, funded: Pairs) -> str | None:
    mine = {p: c for p, c in funded.items() if limit.covers(*p)}
    if mine and limit.kind == "exclude":
        return f"stated: {', '.join(f'{a} in {s}' for a, s in sorted(mine))} is ruled out"
    if not mine or limit.amount is None or limit.kind == "value_per_outcome":
        return None
    if limit.kind == "max_placements":
        most = int(limit.amount)
        said = f"stated: at most {most} placements, plan funds {len(mine)}"
        return said if len(mine) > most else None
    cap = round(limit.amount * 100)
    if limit.kind == "shared_cap":
        total = sum(mine.values())
        return f"stated: shared cap {_usd(cap)} exceeded by {_usd(total)}" if total > cap else None
    if limit.kind == "placement_cap":
        over_pairs = [p for p, c in mine.items() if c > cap]
        return f"stated: placement cap {_usd(cap)} exceeded at {over_pairs}" if over_pairs else None
    part = [p for p, c in mine.items() if c != cap]
    return f"stated: block of {_usd(cap)} bought in part at {part}" if part else None


def stated(form: ConstraintForm, funded: Pairs) -> list[str]:
    found = (_broken(limit, funded) for limit in form.limits)
    return [
        f"{problem} ('{limit.quote}')"
        for limit, problem in zip(form.limits, found, strict=True)
        if problem
    ]


def funded_cents(plan: Plan) -> Pairs:
    pairs: Pairs = {}
    for ad, scope, cents in plan.allocations:
        pairs[ad, scope] = pairs.get((ad, scope), 0) + cents
    return pairs


def fractions(raw: dict[str, Any]) -> list[str]:
    amounts = [a["allocation_usd"] for a in raw["allocations"]] + [raw["unallocated_budget_usd"]]
    if all(float(a).is_integer() for a in amounts):
        return []
    return ["money: every amount must be in whole dollars"]


def verify_row(task: Task, form: ConstraintForm, row: dict[str, str]) -> list[str]:
    """Every broken rule in a finished CSV row: money rules, second limit, stated limits."""
    plan = parse_plan(row)
    funded = funded_cents(plan)
    results = task.evidence.results(task.request)
    return check(task.case, plan) + unproven(task, funded, results) + stated(form, funded)


def verify(task: Task, form: ConstraintForm, raw: dict[str, Any]) -> list[str]:
    """Every broken rule, or an empty list."""
    return fractions(raw) + verify_row(task, form, to_row(task.request["case_id"], raw))
