"""L2: what can be checked on any case without an answer key.

Four parts, averaged: no broken rule; metric rows agree with what the gated evidence computes;
completed comparisons name real arms; every number in the text is traceable and agrees with the
plan. A model turns the text into claims (claims); code compares them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from itertools import permutations
from typing import Any

import comparisons
from data import parse_plan
from evidence import Result, case_file
from form import ConstraintForm
from llm import Session
from plan import TEXT, _array, _object
from rules import check
from settings import model
from task import Task
from verify import funded_cents, meets, stated, unproven

TOLERANCE = 0.011
CLAIM = _object(
    kind={"type": "string", "enum": ["allocation", "unallocated", "number"]},
    ad_id={"type": ["string", "null"]},
    scope_id={"type": ["string", "null"]},
    value={"type": "number"},
    quote=TEXT,
)
CLAIMS_SCHEMA = _object(claims=_array(CLAIM))


def claims(session: Session, row: dict[str, str]) -> list[dict[str, Any]]:
    """The model only copies numbers out of the text. It never sees the plan's amounts."""
    from dataclasses import replace  # noqa: PLC0415

    text = {
        "rationale": row["rationale"],
        "comparisons": json.loads(row["comparisons_json"]),
        "creative": json.loads(row["creative_recommendations_json"]),
    }
    session = replace(
        session,
        model=model("extractor"),
        effort="low",
        system="Copy every numeric statement out of the text. kind allocation: money is said to go "
        "to an ad. unallocated: money is said to be left unspent. number: anything else. Never "
        "compute or correct. Skip dates, IDs, times within a video (such as 3.8s) and numbers that "
        "are part of a product name. scope_id only when the text gives a scope_ ID.",
    )
    answer = session.ask("claims", json.dumps(text), CLAIMS_SCHEMA)
    return list(answer["claims"])


def computed_primary(task: Task, result: Result, values: dict[str, float]) -> float | None:
    objective = task.request["objective"]
    if not result.outcomes:
        return None
    if objective == "cost_per_outcome":
        return result.spend / result.outcomes
    if objective == "max_confirmed_outcomes":
        return float(result.outcomes)
    value = values.get(result.ad, float(task.request["outcome_value_usd"] or 0))
    if not value:
        return None
    incentive = float(task.request["incentive_cost_usd"] or 0)
    return result.outcomes * (value - incentive) - result.spend


def _values(form: ConstraintForm) -> dict[str, float]:
    return {
        ad: limit.amount
        for limit in form.limits
        if limit.kind == "value_per_outcome" and limit.amount is not None
        for ad in limit.ad_ids
    }


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= max(TOLERANCE, 0.005 * abs(b))


def _metric_marks(task: Task, result: Result, said: dict[str, Any]) -> float:
    want = said["want"]
    second = said.get("secondary") or {}
    pending = said["primary"]["status"] in ("pending", "unavailable")
    # A projection at a booking price cannot be recomputed from past totals, so it is not marked.
    checks = [
        said.get("projected", False)
        or _close(said["primary"]["value"], want)
        or (want is None and result.outcomes is not None),
        pending == (result.outcomes is None),
        _close(second.get("value"), result.secondary),
        second.get("meets_limit") == meets(task.request, result.secondary),
    ]
    return float(sum(checks) / len(checks))


def metrics_agree(task: Task, form: ConstraintForm, row: dict[str, str]) -> float:
    said = {
        (m["ad_variant_id"], m["scope"]["scope_id"]): m
        for m in json.loads(row["decision_metrics_json"])
    }
    values = _values(form)
    net = task.request["objective"] == "net_value"
    blocks = [x for x in form.limits if x.kind == "block_price"] if net else []
    marks = [
        _metric_marks(
            task,
            r,
            {
                **said[r.ad, r.scope],
                "want": computed_primary(task, r, values),
                "projected": any(x.covers(r.ad, r.scope) for x in blocks)
                or said[r.ad, r.scope]["primary"]["status"] == "projected",
            },
        )
        if (r.ad, r.scope) in said
        else 0.0
        for r in task.evidence.results(task.request)
    ]
    return sum(marks) / len(marks) if marks else 1.0


def comparisons_valid(task: Task, row: dict[str, str]) -> float:
    """Comparison IDs exist: each analyzed comparison names a recorded comparison and its arms.
    Code copies these IDs from the records, so this part is close to 1.0 by construction; it
    guards the copy, not the reasoning. `comparison_credit` checks the reasoning."""
    arms: dict[str, set[str]] = {}
    for t in case_file(task.request, task.evidence, task.root)["ab_tests"]:
        arms.setdefault(t["comparison_id"], set()).add(t["arm_id"])
    done = [c for c in json.loads(row["comparisons_json"]) if c["status"] == "analyzed"]
    good = [c["comparison_id"] in arms and set(c["arms"]) <= arms[c["comparison_id"]] for c in done]
    return sum(good) / len(good) if good else 1.0


def comparison_credit(task: Task, row: dict[str, str]) -> float:
    """Share of creative credits that rest on a comparison the code verdict calls valid
    (isolated change, settled and published arms, enough outcomes). 1.0 when nothing is credited."""
    records = case_file(task.request, task.evidence, task.root)
    analyzed = {
        c["comparison_id"]
        for c in json.loads(row["comparisons_json"])
        if c["status"] == "analyzed" and c.get("comparison_id")
    }
    sources = json.loads(row["creative_recommendations_json"])
    credited = sorted({r["source_id"] for r in sources if r.get("source_id") in analyzed})
    if not credited:
        return 1.0
    good = []
    for cid in credited:
        total = sum(t["comparison_id"] == cid for t in task.evidence.tests)
        visible = sum(t["comparison_id"] == cid for t in records["ab_tests"])
        good.append(comparisons.verdict(records, total - visible, cid).valid)
    return sum(good) / len(good)


def _numbers_in(value: Any) -> list[float]:
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, dict):
        return [n for v in value.values() for n in _numbers_in(v)]
    if isinstance(value, list | tuple):
        return [n for v in value for n in _numbers_in(v)]
    return []


def _between(task: Task, values: dict[str, float]) -> list[float]:
    """Differences and percentage changes between any two placements' computed figures."""
    results = task.evidence.results(task.request)
    columns = (
        [r.outcomes for r in results],
        [r.spend for r in results],
        [computed_primary(task, r, values) for r in results],
        [r.secondary for r in results],
    )
    found = []
    for column in columns:
        known = [v for v in column if v is not None]
        for a, b in permutations(known, 2):
            found.append(a - b)
            if b:
                found += [100 * (a - b) / b, 100 * abs(a - b) / b]
    return found


def traceable(task: Task, form: ConstraintForm, row: dict[str, str]) -> list[float]:
    """Every number the gated evidence, the request or the plan itself can account for."""
    records = case_file(task.request, task.evidence, task.root)
    found = _numbers_in(records)
    for name in ("budget_usd", "outcome_value_usd", "incentive_cost_usd", "secondary_limit_pct"):
        if task.request.get(name):
            found.append(float(task.request[name]))
    values = _values(form)
    for r in task.evidence.results(task.request):
        primary = computed_primary(task, r, values)
        if primary is not None:
            found.append(primary)
        if r.secondary is not None:
            found.append(r.secondary)
    found += _between(task, values)
    plan = parse_plan(row)
    found += [c / 100 for _, _, c in plan.allocations]
    found += [sum(c for _, _, c in plan.allocations) / 100, plan.unallocated_cents / 100]
    found += [limit.amount for limit in form.limits if limit.amount is not None]
    return found


def _claim_holds(claim: dict[str, Any], row: dict[str, str], known: list[float]) -> bool:
    plan = parse_plan(row)
    value = float(claim["value"])
    if claim["kind"] == "unallocated":
        return abs(plan.unallocated_cents / 100 - value) <= TOLERANCE
    if claim["kind"] == "allocation" and claim["ad_id"]:
        # The extractor sees only words, so a place it names that is no scope ID is ignored.
        named = claim["scope_id"] if str(claim["scope_id"]).startswith("scope_") else None
        total = sum(
            c
            for ad, scope, c in plan.allocations
            if ad == claim["ad_id"] and named in (None, scope)
        )
        return abs(total / 100 - value) <= TOLERANCE
    return any(_close(value, n) for n in known)


@dataclass(frozen=True)
class Graded:
    """One row with the case and the stated limits it is graded against."""

    task: Task
    form: ConstraintForm
    row: dict[str, str]


def claims_hold(graded: Graded, said: list[dict[str, Any]]) -> float:
    if not said:
        return 1.0
    known = traceable(graded.task, graded.form, graded.row)
    return float((len(said) - len(unheld(graded, said, known))) / len(said))


def unheld(graded: Graded, said: list[dict[str, Any]], known: list[float]) -> list[dict[str, Any]]:
    """The claims code could not trace or that disagree with the plan."""
    return [c for c in said if not _claim_holds(c, graded.row, known)]


def violations(task: Task, form: ConstraintForm, row: dict[str, str]) -> list[str]:
    plan = parse_plan(row)
    money = funded_cents(plan)
    results = task.evidence.results(task.request)
    return check(task.case, plan) + unproven(task, money, results) + stated(form, money)


def score(graded: Graded, said: list[dict[str, Any]]) -> dict[str, Any]:
    task, form, row = graded.task, graded.form, graded.row
    broken = violations(task, form, row)
    parts = {
        "rules": 0.0 if broken else 1.0,
        "metrics": metrics_agree(task, form, row),
        "comparisons": comparisons_valid(task, row),
        "comparison_credit": comparison_credit(task, row),
        "claims": claims_hold(graded, said),
    }
    known = traceable(task, form, row)
    return {
        "score": sum(parts.values()) / len(parts),
        "parts": parts,
        "violations": broken,
        "unheld": unheld(graded, said, known),
    }
