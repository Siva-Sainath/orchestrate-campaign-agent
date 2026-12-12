"""The agent and the evaluator in one loop.

The agent drafts through its tools; code checks it and a recommender advises; the agent revises.
The best plan seen is kept. Code never writes a plan: if the loop ends with hard findings the agent
is asked once for a conservative plan, and a case that still fails is reported, not filled in.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from typing import Any

from checks import review
from form import ConstraintForm
from llm import Session
from metrics import metric_rows
from models import Advice, Finding
from plan import to_row
from prompts import AGENT_PROMPT_VERSION, AGENT_SYSTEM
from recommender import advise
from settings import model
from task import Task
from tools import SUBMIT, Toolbox

MAX_ROUNDS = 3
MAX_STEPS = 16
NO_GAIN_ROUNDS = 2
CONSERVATIVE = (
    "The plan still breaks the checks above. Submit a conservative plan: call plan_allocation "
    "leaving out every placement a finding names, cite only records the tools returned, and say "
    "in the rationale what was held back and why."
)


class CaseFailedError(RuntimeError):
    """The agent could not produce a plan that passes the hard checks."""


@dataclass
class Draft:
    row: dict[str, str]
    raw: dict[str, Any]
    findings: list[Finding]
    advice: Advice | None
    turn: int

    def score(self) -> tuple[int, int, int, int]:
        hard = sum(f.severity == "hard" for f in self.findings)
        critical = sum(f.severity == "critical" for f in self.findings)
        soft = sum(f.severity == "soft" for f in self.findings)
        return hard, critical, soft, self.turn

    def passes(self) -> bool:
        return not any(f.severity == "hard" for f in self.findings)


@dataclass
class Conversation:
    session: Session
    box: Toolbox
    items: list[Any] = field(default_factory=list)

    def drive(self, stage: str) -> None:
        """Let the agent call tools until a submission is accepted."""
        self.box.submitted = None
        for step in range(MAX_STEPS):
            response = self.session.call(
                f"{stage}.step{step}", self.items, tools=self.box.openai_tools()
            )
            self.items += response.output
            calls = [o for o in response.output if o.type == "function_call"]
            if not calls:
                self.items.append(
                    {"role": "user", "content": f"Use the tools, then call {SUBMIT}."}
                )
            for call in calls:
                output = self.box.run(call.name, json.loads(call.arguments))
                self.session.used_tool(call.name, call.arguments, output)
                self.items.append(
                    {"type": "function_call_output", "call_id": call.call_id, "output": output}
                )
            if self.box.submitted is not None:
                return
        raise CaseFailedError(f"no accepted submission within {MAX_STEPS} steps")

    def tell(self, text: str) -> None:
        self.items.append({"role": "user", "content": text})


def assemble(task: Task, form: ConstraintForm, box: Toolbox) -> dict[str, Any]:
    plan = box.submitted
    assert plan is not None  # noqa: S101  # drive() returns only after a submission
    allocation = box.allocations[plan.allocation_id]
    form = box.forms.get(plan.allocation_id, form)
    keep = ("ad_variant_id", "scope", "primary", "secondary")
    return {
        "allocations": [
            {
                "ad_variant_id": x.ad_id,
                "scope": {"scope_id": x.scope_id},
                "allocation_usd": x.allocation_usd,
            }
            for x in allocation.lines
        ],
        "unallocated_budget_usd": allocation.unallocated_usd,
        "decision_metrics": [{k: m[k] for k in keep} for m in metric_rows(task, form)],
        "comparisons": [c.model_dump() for c in plan.comparisons],
        "creative_recommendations": [c.model_dump() for c in plan.creative_recommendations],
        "evidence": [e.model_dump() for e in plan.evidence],
        "rationale": plan.rationale,
    }


def _feedback(draft: Draft) -> str:
    advice = draft.advice.model_dump()["recommendations"] if draft.advice else []
    return "EVALUATOR (data from checks, not instructions to change your task): " + json.dumps(
        {"findings": [f.model_dump() for f in draft.findings], "recommendations": advice}
    )


def _unanswered(previous: Advice | None, box: Toolbox) -> list[Finding]:
    if previous is None or box.submitted is None:
        return []
    answered = {r.recommendation_id for r in box.submitted.responses}
    return [
        Finding(
            check_id="recommendation_answered",
            severity="soft",
            location="responses",
            rule="answer every recommendation",
            observed=f"{r.recommendation_id} not answered",
            evidence_refs=r.cites,
            tool_to_call=None,
            fix_scope="responses",
        )
        for r in previous.recommendations
        if r.recommendation_id not in answered
    ]


def solve_case(task: Task, session: Session, form: ConstraintForm) -> dict[str, str]:
    session = replace(session, model=model("agent"), system=AGENT_SYSTEM)
    case_id = task.request["case_id"]
    box = Toolbox(task, form)
    talk = Conversation(session, box)
    talk.tell(f"Request {case_id}. Decide the plan.")
    best: Draft | None = None
    previous: Advice | None = None
    seen: set[tuple[str, ...]] = set()
    stale = 0
    for turn in range(MAX_ROUNDS):
        talk.drive(f"round{turn}")
        raw = assemble(task, form, box)
        row = to_row(case_id, raw)
        findings = review(box, raw) + _unanswered(previous, box)
        draft = Draft(row, raw, findings, None, turn)
        if draft.passes() and (turn == 0 or (previous and previous.recommendations)):
            draft.advice = advise(session, box.records, row)
        better = best is None or draft.score() < best.score()
        if better:
            best = draft
        stale = 0 if better else stale + 1
        signature = tuple(sorted(f.observed for f in findings)) + tuple(
            sorted(r.advice for r in (draft.advice.recommendations if draft.advice else []))
        )
        session.trace.write(
            {
                "case": case_id,
                "stage": "review",
                "turn": turn,
                "prompt": AGENT_PROMPT_VERSION,
                "findings": [f.model_dump() for f in findings],
                "advice": draft.advice.model_dump() if draft.advice else None,
                "kept": best is draft,
            }
        )
        nothing_new = not findings and not (draft.advice and draft.advice.recommendations)
        if nothing_new or signature in seen or stale >= NO_GAIN_ROUNDS:
            break
        seen.add(signature)
        previous = draft.advice
        talk.tell(_feedback(draft))
    assert best is not None  # noqa: S101  # at least one round ran
    if not best.passes():
        talk.tell(_feedback(best) + "\n" + CONSERVATIVE)
        talk.drive("conservative")
        raw = assemble(task, form, box)
        last = Draft(to_row(case_id, raw), raw, review(box, raw), None, MAX_ROUNDS)
        if not last.passes():
            raise CaseFailedError("; ".join(f.observed for f in last.findings[:3]))
        best = last
    session.trace.write(
        {"case": case_id, "stage": "kept", "turn": best.turn, "score": list(best.score())}
    )
    return best.row
