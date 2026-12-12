"""Design 1: one model that looks things up with tools, tries a plan, then submits it."""

from __future__ import annotations

import json
from typing import Any

from baseline import plan
from directives import FULL_SCHEMA, Directives
from evidence import case_file
from llm import Session
from task import Task

MAX_STEPS = 8
SECTIONS = {
    "brief": ("request", "brief"),
    "performance": ("scopes", "results", "ad_limits"),
    "reports": ("deliveries", "outcome_reports", "secondary_reports"),
    "tests": ("ab_tests",),
    "creatives": ("ads", "video_segments"),
}


def _tool(name: str, description: str, parameters: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": parameters,
        "strict": True,
    }


TOOLS = [
    _tool(
        "look_up",
        "Retrieve one section of this case's records.",
        {
            "type": "object",
            "properties": {"section": {"type": "string", "enum": list(SECTIONS)}},
            "required": ["section"],
            "additionalProperties": False,
        },
    ),
    _tool("preview", "Compute the plan your decisions would produce.", FULL_SCHEMA),
    _tool("submit", "Submit your final decisions.", FULL_SCHEMA),
]


def solve(task: Task, session: Session) -> dict[str, str]:
    records = case_file(task.request, task.evidence)
    question = task.request["question"]
    items: list[Any] = [
        {
            "role": "user",
            "content": f"Case {task.request['case_id']}. Question: {question}\nLook up what "
            "you need, preview, then submit.",
        }
    ]
    for step in range(MAX_STEPS):
        response = session.call(f"step{step}", items, tools=TOOLS)
        items += response.output
        calls = [o for o in response.output if o.type == "function_call"]
        if not calls:
            items.append({"role": "user", "content": "Call submit with your decisions."})
        for call in calls:
            arguments = json.loads(call.arguments)
            if call.name == "submit":
                given = Directives.parse(arguments, question)
                return plan(task, given)
            if call.name == "look_up":
                result: Any = {k: records[k] for k in SECTIONS[arguments["section"]]}
            else:
                given = Directives.parse(arguments, question)
                preview = plan(task, given)
                result = {k: preview[k] for k in ("allocations_json", "decision_metrics_json")}
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(result, default=str),
                }
            )
    raise RuntimeError("no plan submitted within the step limit")
