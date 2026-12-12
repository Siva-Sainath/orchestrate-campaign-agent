"""Design 2: separate heads. Read the money rules, compute in code, then advise."""

from __future__ import annotations

import json

from baseline import plan
from directives import ADVICE_SCHEMA, MONEY_SCHEMA, Directives
from evidence import case_file
from llm import Session
from task import Task


def solve(task: Task, session: Session) -> dict[str, str]:
    records = case_file(task.request, task.evidence)
    question = task.request["question"]
    offered = {k: records[k] for k in ("request", "brief", "scopes", "ads", "results")}
    money = session.ask(
        "read_rules",
        "Fill only the money fields from what the question states.\n" + json.dumps(offered),
        MONEY_SCHEMA,
    )
    computed = plan(task, Directives.parse(money, question))
    keys = ("allocations_json", "unallocated_budget_usd", "decision_metrics_json")
    decided = {k: computed[k] for k in keys}
    advice = session.ask(
        "advise",
        "The allocation below is final. Write the comparisons, creative advice, evidence and "
        f"rationale for it.\nPLAN: {json.dumps(decided)}\nRECORDS: {json.dumps(records)}",
        ADVICE_SCHEMA,
    )
    given = Directives.parse({**money, **advice}, question)
    return plan(task, given)
