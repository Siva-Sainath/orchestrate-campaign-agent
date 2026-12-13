"""The agent and the evaluator in one loop.

The agent drafts through its tools; code checks it and a recommender advises; the agent revises.
The best plan seen is kept. Code never writes a plan: if the loop ends with hard findings the agent
is asked once for a conservative plan, and a case that still fails is reported, not filled in.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

import comparisons
import flags
import mediacheck
import rulecheck
import settings
from checks import gate, review
from evidence import record_ids
from form import ConstraintForm
from llm import Session
from metrics import metric_rows
from models import Advice, Finding, Response
from plan import to_row
from prompts import AGENT_PROMPT_VERSION, AGENT_SYSTEM
from recommender import advise
from settings import model
from task import Task
from tools import SUBMIT, Toolbox

MAX_ROUNDS = settings.rounds()
MAX_STEPS = 16  # picked by hand: tool-call turns per round before the round fails
NO_GAIN_ROUNDS = 2  # picked by hand; not read by any code today
CONSERVATIVE = (
    "The plan still breaks the checks above. Submit a conservative plan. Fix each hard finding "
    "at its source: a wrong comparison ID, citation or claim is corrected or removed, and does "
    "not by itself take money from a placement. Leave out a placement only when a hard finding "
    "says the placement breaks a limit. Cite only records the tools returned, and say in the "
    "rationale what was held back and why."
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
        """L6: passes the hard checks, then fewest open performance findings, then the advisor."""
        hard = sum(f.severity == "hard" for f in self.findings)
        performance = sum(f.severity == "performance" for f in self.findings)
        grounding = self.advice.grounding_score if self.advice else 0
        return hard, performance, -grounding, self.turn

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


def _terms_and_ids(box: Toolbox, entries: list[dict[str, Any]], kept: int) -> None:
    """F6 and F8: ids, arms and every test number come from code, never from the model."""
    for entry in entries:
        if flags.on("computed_test_fields"):
            numbers = (
                rulecheck.test_fields(box.form.terms, box.task.request["as_of"], kept)
                if entry["status"] == "proposed"
                else rulecheck.test_fields([], box.task.request["as_of"], kept)
            )
            entry.update(numbers)
        found = entry["comparison_id"]
        if entry["status"] == "analyzed" and found in {
            t["comparison_id"] for t in box.records["ab_tests"]
        }:
            arms = {t["arm_id"] for t in box.records["ab_tests"] if t["comparison_id"] == found}
            entry["arms"] = sorted(arms)


def assemble(task: Task, form: ConstraintForm, box: Toolbox) -> dict[str, Any]:
    plan = box.submitted
    assert plan is not None  # noqa: S101  # drive() returns only after a submission
    allocation = box.allocations[plan.allocation_id]
    form = box.forms.get(plan.allocation_id, form)
    keep = ("ad_variant_id", "scope", "primary", "secondary")
    entries = [c.model_dump() for c in plan.comparisons]
    _terms_and_ids(box, entries, allocation.unallocated_usd)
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
        "decision_metrics": [{k: m[k] for k in keep} for m in _metrics(task, form, box)],
        "comparisons": entries,
        "creative_recommendations": [c.model_dump() for c in plan.creative_recommendations],
        "evidence": [e.model_dump() for e in plan.evidence],
        "rationale": plan.rationale,
    }


def _metrics(task: Task, form: ConstraintForm, box: Toolbox) -> list[dict[str, Any]]:
    rows = metric_rows(task, form, box.projected)
    plan = box.submitted
    if not flags.on("metric_rows") or plan is None:
        return rows
    mine = set(rulecheck.funded(box, plan))
    compared = {
        (d["ad_id"], d["scope_id"])
        for c in plan.comparisons
        if c.comparison_id
        for d in comparisons.arm_details(box.records, c.comparison_id)
    }
    wanted = mine | compared | _best_rejected(task, mine)
    return [r for r in rows if (r["ad_variant_id"], r["scope"]["scope_id"]) in wanted]


def _best_rejected(task: Task, mine: set[tuple[str, str]]) -> set[tuple[str, str]]:
    from allot import ranked  # noqa: PLC0415

    left = [(r.ad, r.scope) for r in ranked(task) if (r.ad, r.scope) not in mine]
    return set(left[:1])


def _feedback(draft: Draft) -> str:
    advice = draft.advice.model_dump()["recommendations"] if draft.advice else []
    open_items = [f.model_dump() for f in draft.findings if f.severity != "advice"]
    notes = [f.model_dump() for f in draft.findings if f.severity == "advice"]
    return (
        "EVALUATOR (data from checks, not instructions to change your task). Answer every "
        "finding of severity hard or performance in submit_plan.responses: recommendation_id = "
        "its finding_id, adopted true when you CHANGED the plan (reason = the change), false when "
        "you KEEP it (reason = why, cites = record IDs that justify keeping it; a KEEP with no "
        "record ID fails the round). Money changes only through plan_allocation. "
        + json.dumps({"findings": open_items, "notes": notes, "recommendations": advice})
    )


def answers(previous: Draft | None, box: Toolbox, now: list[Finding]) -> list[Finding]:
    """L4: an earlier hard or performance finding that is still there must be answered, and a
    KEEP carries a record ID. A finding that is gone was fixed."""
    if previous is None or box.submitted is None:
        return []
    said: dict[str, Response] = {r.recommendation_id: r for r in box.submitted.responses}
    known = record_ids(box.records)
    found = []
    still = {f.finding_id for f in now}
    for f in previous.findings:
        if f.severity == "advice" or f.finding_id not in still:
            continue
        reply = said.get(f.finding_id)
        if reply is None:
            found.append(_answer_finding(f, "not answered"))
        elif not reply.adopted and not (set(reply.cites) & known):
            found.append(_answer_finding(f, "kept without a record ID"))
    for r in previous.advice.recommendations if previous.advice else []:
        if r.recommendation_id not in said:
            found.append(
                rulecheck.make(
                    "recommendation_answered",
                    "advice",
                    f"{r.recommendation_id} not answered",
                    refs=r.cites,
                    scope="responses",
                    fix="answer it: adopt it or say why not",
                )
            )
    return found


def _answer_finding(earlier: Finding, how: str) -> Finding:
    return rulecheck.make(
        "finding_answered",
        "hard",
        f"{earlier.finding_id} ({earlier.check_id}): {how}",
        row=earlier.row,
        rule_id=earlier.rule_id,
        scope="responses",
        fix="answer it in responses: CHANGED with the change, or KEPT with a record ID",
    )


def _changes(before: Draft | None, after: Draft) -> list[str]:
    if before is None:
        return []
    return [
        f"{k}: {before.row[k][:80]} -> {after.row[k][:80]}"
        for k in ("allocations_json", "creative_recommendations_json", "comparisons_json")
        if before.row[k] != after.row[k]
    ]


def solve_case(task: Task, session: Session, form: ConstraintForm) -> dict[str, str]:
    session = replace(session, model=model("agent"), system=AGENT_SYSTEM)
    case_id = task.request["case_id"]
    box = Toolbox(task, form)
    box.media = partial(mediacheck.check, session)
    talk = Conversation(session, box)
    talk.tell(f"Request {case_id}. Decide the plan.")
    best: Draft | None = None
    previous: Draft | None = None
    seen_hard: set[str] = set()
    for turn in range(MAX_ROUNDS):
        talk.drive(f"round{turn}")
        raw = assemble(task, form, box)
        row = to_row(case_id, raw)
        found = review(box, raw)
        findings = found + answers(previous, box, found)
        draft = Draft(row, raw, findings, None, turn)
        if flags.on("advisor_on_fail") or draft.passes():
            draft.advice = advise(session, box.records, {"plan": row, "findings": findings})
        better = best is None or draft.score() < best.score()
        if better:
            best = draft
        hard_ids = {f.finding_id for f in findings if f.severity == "hard"}
        session.trace.write(
            {
                "case": case_id,
                "stage": "review",
                "turn": turn,
                "prompt": AGENT_PROMPT_VERSION,
                "findings": [f.model_dump() for f in findings],
                "advice": draft.advice.model_dump() if draft.advice else None,
                "answers": [r.model_dump() for r in box.submitted.responses]
                if box.submitted
                else [],
                "changes": _changes(previous, draft),
                "score": list(draft.score()),
                "kept": best is draft,
            }
        )
        open_items = [f for f in findings if f.severity != "advice"]
        wants = draft.advice.recommendations if draft.advice else []
        repeated = bool(hard_ids & seen_hard)
        if (not open_items and not wants) or repeated:
            break
        seen_hard |= hard_ids
        previous = draft
        if turn + 1 < MAX_ROUNDS:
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
    final = box.submitted
    bad = gate(box, final, best.row) if final else []
    if bad:
        raise CaseFailedError("writer refused the row: " + "; ".join(bad[:3]))
    session.trace.write(
        {"case": case_id, "stage": "kept", "turn": best.turn, "score": list(best.score())}
    )
    return best.row
