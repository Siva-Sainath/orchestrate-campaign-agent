"""Control setup: the model does the money math itself; code only checks it."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from baseline import plan
from data import parse_plan
from directives import ADVICE, Directives
from evidence import case_file
from llm import SYSTEM, Session
from rules import check
from task import Task

_TEXT = {"type": "string"}
_NUMBER = {"type": ["number", "null"]}


def _strict(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


_STATUS = {
    "type": "string",
    "enum": ["confirmed", "pending", "unavailable", "partial_window", "projected"],
}
_PRIMARY = _strict({"name": _TEXT, "value": _NUMBER, "unit": _TEXT, "status": _STATUS})
_SECONDARY = _strict(
    {
        "name": _TEXT,
        "value": _NUMBER,
        "unit": _TEXT,
        "status": _STATUS,
        "operator": _TEXT,
        "limit": {"type": "number"},
        "meets_limit": {"type": ["boolean", "null"]},
    }
)
_SCOPE = _strict({"scope_id": _TEXT})
SCHEMA = _strict(
    {
        "allocations": {
            "type": "array",
            "items": _strict(
                {"ad_variant_id": _TEXT, "scope": _SCOPE, "allocation_usd": {"type": "number"}}
            ),
        },
        "unallocated_budget_usd": {"type": "number"},
        "decision_metrics": {
            "type": "array",
            "items": _strict(
                {
                    "ad_variant_id": _TEXT,
                    "scope": _SCOPE,
                    "primary": _PRIMARY,
                    "secondary": _SECONDARY,
                }
            ),
        },
        **ADVICE,
    }
)


CODE_DOES_MATH = "Code does all arithmetic, caps and eligibility from recorded data; "
YOU_DO_MATH = "You do all arithmetic, caps and eligibility from the records yourself; "
DEFINITIONS = (
    "Report one metric row for every eligible client placement that delivered. Primary name is "
    "the request objective: cost_per_outcome = spend / qualifying outcomes (USD); "
    "max_confirmed_outcomes = qualifying outcomes (count); net_value = outcomes x (value - "
    "incentive) - spend (USD). Secondary = 100 x numerator / denominator (percent). Use the "
    "latest report settled by as_of; 'confirmed' if settled, 'pending' if not. Fund the best "
    "passing placements first, each up to the lowest of budget left, scope cap and ad limit.\n"
)


def solve(task: Task, session: Session) -> dict[str, str]:
    records = case_file(task.request, task.evidence)
    records.pop("results")
    session = replace(session, system=SYSTEM.replace(CODE_DOES_MATH, YOU_DO_MATH))
    prompt = DEFINITIONS + json.dumps(records)
    given_text = task.request["question"]
    for attempt in range(2):
        raw = session.ask(f"freehand{attempt}", prompt, SCHEMA)
        row = plan(task, Directives.parse(raw, given_text))
        row["allocations_json"] = json.dumps(raw["allocations"])
        row["decision_metrics_json"] = json.dumps(raw["decision_metrics"])
        row["unallocated_budget_usd"] = str(raw["unallocated_budget_usd"])
        problems = check(task.case, parse_plan(row))
        if not problems:
            return row
        prompt += f"\nYour last plan broke these rules, fix them: {problems}"
    raise RuntimeError("model plan still broke a rule after one repair")
