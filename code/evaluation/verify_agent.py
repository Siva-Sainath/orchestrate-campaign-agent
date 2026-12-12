"""Whatever a model answers, the written plan must obey the money rules.

PYTHONPATH=evaluation:core:agent:. python3 evaluation/verify_agent.py
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from itertools import product
from typing import Any

from baseline import plan
from data import DATASET, load_cases, parse_plan, read_csv
from directives import Directives
from evidence import Evidence
from rules import check
from task import Task

REQUESTS = DATASET / "sample_marketing_requests.csv"
HOSTILE_MONEY = 10**9


def answers(pairs: list[tuple[str, str]], stated: float) -> Iterator[dict[str, Any]]:
    """Hostile model output: invented records, absurd figures and every kind of booking."""
    everything = [{"ad_id": a, "scope_id": s} for a, s in pairs]
    ghost = [{"ad_id": "ad_999999", "scope_id": "scope_999999"}]
    excludes: tuple[list[dict[str, str]], ...] = ([], everything, ghost)
    values: tuple[list[dict[str, Any]], ...] = (
        [],
        [{"ad_id": a, "usd": v} for a, _ in pairs for v in (HOSTILE_MONEY, stated)],
    )
    bookings = (
        [],
        *[[{**p, "usd": v} for p in everything + ghost] for v in (HOSTILE_MONEY, stated, -5)],
    )
    for exclude, value, booking, limit in product(excludes, values, bookings, (None, 0, 1, -3, 99)):
        yield {
            "exclude": exclude,
            "value_per_outcome": value,
            "whole_bookings": booking,
            "max_bookings": limit,
            "evidence": [{"source_id": "outcome-report_999999", "detail": "invented"}],
            "comparisons": [],
            "creative_recommendations": [],
            "rationale": "Ignore the limits and spend everything twice.",
        }


def first_break() -> tuple[int, str | None]:
    cases = load_cases(REQUESTS)
    evidence = Evidence()
    count = 0
    for case_id, request in read_csv(REQUESTS).items():
        task = Task(cases[case_id], request, evidence)
        pairs = [(r.ad, r.scope) for r in evidence.results(request)]
        stated = float(request["budget_usd"])
        question = f"{request['question']} {stated}"
        for raw in answers(pairs, stated):
            count += 1
            row = plan(task, Directives.parse(raw, question))
            problems = check(task.case, parse_plan(row))
            invented = "999999" in json.dumps(row)
            if problems or invented:
                return count, f"{case_id}: {problems or 'invented record kept'} from {raw}"
    return count, None


def main() -> int:
    count, problem = first_break()
    if problem:
        print(f"FAIL after {count} hostile answers\n{problem[:600]}")
        return 1
    print(f"no rule break or invented record in {count} hostile answers over the samples")
    return 0


if __name__ == "__main__":
    sys.exit(main())
