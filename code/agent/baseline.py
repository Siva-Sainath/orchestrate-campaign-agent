"""Plain-code plan with no model: the score any agent has to beat.

python3 solver/baseline.py REQUESTS.csv OUTPUT.csv
"""

from __future__ import annotations

import csv
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from allocate import Booking, allocate
from data import load_cases, read_csv
from directives import Directives, Pair
from evidence import Evidence, Result, case_file, record_ids
from rules import Case, current_limit
from task import Task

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


@dataclass(frozen=True)
class Goal:
    objective: str
    value: float
    incentive: float
    operator: str
    limit: float

    @classmethod
    def of(cls, request: dict[str, str]) -> Goal:
        return cls(
            request["objective"],
            float(request["outcome_value_usd"] or 0),
            float(request["incentive_cost_usd"] or 0),
            request["secondary_operator"],
            float(request["secondary_limit_pct"]),
        )

    def meets(self, rate: float | None) -> bool | None:
        if rate is None:
            return None
        return rate <= self.limit if self.operator == "<=" else rate >= self.limit

    def primary(self, result: Result) -> float | None:
        if not result.outcomes:
            return None
        if self.objective == "cost_per_outcome":
            return result.spend / result.outcomes
        if self.objective == "max_confirmed_outcomes":
            return float(result.outcomes)
        return result.outcomes * (self.value - self.incentive) - result.spend

    def rank(self, result: Result) -> float | None:
        """Lower is better; None means never fund."""
        primary = self.primary(result)
        if primary is None or not result.spend or not self.meets(result.secondary):
            return None
        if self.objective == "cost_per_outcome":
            return primary
        if self.objective == "max_confirmed_outcomes":
            return -primary / result.spend
        return -primary / result.spend if primary > 0 else None


def _money(cents: int) -> float | int:
    return cents // 100 if cents % 100 == 0 else cents / 100


def _project(result: Result, price: int | None) -> Result:
    """Outcomes a booking of this price would buy at the historical rate, rounded down."""
    if price is None or result.outcomes is None or not result.spend:
        return result
    outcomes = result.outcomes * price // round(result.spend * 100)
    return replace(result, spend=price / 100, outcomes=outcomes, projected=True)


def _status(result: Result) -> str:
    if result.outcomes is None:
        return "pending"
    return "projected" if result.projected else "confirmed"


def _metric(result: Result, goal: Goal, request: dict[str, str]) -> dict[str, Any]:
    primary = goal.primary(result)
    units = {"max_confirmed_outcomes": "count"}
    return {
        "ad_variant_id": result.ad,
        "scope": {"scope_id": result.scope},
        "primary": {
            "name": goal.objective,
            "value": None if primary is None else round(primary, 2),
            "unit": units.get(goal.objective, "USD"),
            "status": _status(result),
        },
        "secondary": {
            "name": request["secondary_metric"],
            "value": None if result.secondary is None else round(result.secondary, 2),
            "unit": "percent",
            "status": "pending" if result.secondary is None else "confirmed",
            "operator": goal.operator,
            "limit": goal.limit,
            "meets_limit": goal.meets(result.secondary),
        },
    }


def _block_prices(case: Case, results: list[Result], given: Directives) -> dict[Pair, int]:
    """When only one block may be bought, the recorded ad limit is that block's price."""
    prices = dict(given.whole_bookings)
    if given.max_bookings != 1:
        return prices
    for result in results:
        scope = case.scopes.get(result.scope)
        limit = scope and current_limit(scope.limits.get(result.ad, ()), case.as_of)
        if limit:
            prices.setdefault((result.ad, result.scope), limit.max_cents)
    return prices


def _rank(result: Result, goal: Goal, given: Directives) -> float | None:
    pair = (result.ad, result.scope)
    if pair in given.exclude:
        return None
    if result.ad in given.value_per_outcome:
        goal = replace(goal, value=given.value_per_outcome[result.ad])
    score = goal.rank(result)
    primary = goal.primary(result)
    pick_one = given.max_bookings == 1
    if score is None or primary is None or not pick_one:
        return score
    return primary if goal.objective == "cost_per_outcome" else -primary


def plan(task: Task, given: Directives | None = None) -> dict[str, str]:
    case, request, evidence = task.case, task.request, task.evidence
    given = given or Directives()
    goal = Goal.of(request)
    found = evidence.results(request)
    prices = _block_prices(case, found, given)
    results = [_project(r, prices.get((r.ad, r.scope))) for r in found]
    scored = [(_rank(r, goal, given), r) for r in results]
    ordered = sorted(
        ((score, r) for score, r in scored if score is not None),
        key=lambda pair: (pair[0], pair[1].ad, pair[1].scope),
    )
    known = record_ids(case_file(request, evidence))
    given = _only_known(given, known, evidence)
    booking = Booking(prices, given.max_bookings)
    chosen = allocate(case, [(r.ad, r.scope) for _, r in ordered], booking)
    spent = sum(a.cents for a in chosen)
    valued = {
        r.ad: replace(goal, value=given.value_per_outcome.get(r.ad, goal.value)) for r in results
    }
    fields: dict[str, Any] = {
        "allocations_json": [
            {
                "ad_variant_id": a.ad,
                "scope": {"scope_id": a.scope},
                "allocation_usd": _money(a.cents),
            }
            for a in chosen
        ],
        "decision_metrics_json": [_metric(r, valued[r.ad], request) for r in results],
        "creative_recommendations_json": _compact(given.creative),
        "comparisons_json": _compact(given.comparisons),
        "evidence_refs_json": _references(case, {request["case_id"], *_record_ids(results)}, given),
    }
    row = {name: json.dumps(value, separators=(",", ":")) for name, value in fields.items()}
    row["case_id"] = request["case_id"]
    row["unallocated_budget_usd"] = str(_money(case.budget_cents - spent))
    row["rationale"] = given.rationale or (
        "Funds settled options that pass the limit, best first, up to each cap."
    )
    return row


def _compact(items: tuple[dict[str, Any], ...]) -> list[dict[str, Any]]:
    keep_null = ("comparison_id", "ad_variant_id")
    return [{k: v for k, v in item.items() if v is not None or k in keep_null} for item in items]


def _only_known(given: Directives, known: set[str], evidence: Evidence) -> Directives:
    """Drop advice that names a record, arm or ad this case does not have."""
    arms = {(t["comparison_id"], t["arm_id"]) for t in evidence.tests}
    comparisons = tuple(
        c
        for c in given.comparisons
        if c["status"] == "proposed"
        or (c["comparison_id"] in known and all((c["comparison_id"], a) in arms for a in c["arms"]))
    )
    creative = tuple(
        c for c in given.creative if c["ad_variant_id"] is None or c["ad_variant_id"] in known
    )
    notes = tuple(e for e in given.evidence if e["source_id"] in known)
    return replace(given, comparisons=comparisons, creative=creative, evidence=notes)


def _record_ids(results: list[Result]) -> set[str]:
    return {r.scope for r in results} | {s for r in results for s in r.sources}


def _references(case: Case, used: set[str], given: Directives) -> list[dict[str, str]]:
    """Only records that exist and were published by the cutoff can be cited."""
    notes = {e["source_id"]: e["detail"] for e in given.evidence}
    cited = {*used, *notes}
    cited.update(c["comparison_id"] for c in given.comparisons if c.get("comparison_id"))
    cited.update(c["source_id"] for c in given.creative if c.get("source_id"))
    return [
        {"source_id": s, "detail": notes.get(s, "used in this plan")}
        for s in sorted(cited)
        if s in case.source_dates and (case.source_dates[s] or "") <= case.as_of
    ]


def solve(requests: Path, evidence: Evidence) -> dict[str, dict[str, str]]:
    cases = load_cases(requests)
    return {c: plan(Task(cases[c], r, evidence)) for c, r in read_csv(requests).items()}


def write(plans: dict[str, dict[str, str]], output: Path) -> None:
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(plans.values())


def main() -> int:
    requests, output = Path(sys.argv[1]), Path(sys.argv[2])
    write(solve(requests, Evidence()), output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
