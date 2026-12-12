"""A2, multi-stage: reader, evidence analyst, creative analyst, planner, critic.

The reader is the shared form (form.py). Each stage hands the next a typed object.
"""

from __future__ import annotations

import json
import threading
from contextlib import closing
from dataclasses import replace
from typing import Any

import creative
from evidence import case_file
from job import Job
from llm import Session
from loop import Kit, tool, until_submitted
from plan import MAYBE_FLAG, MAYBE_NUMBER, PLAN_SCHEMA, TEXT, _array, _object
from prompts import PLAN_RULES
from settings import model
from toolbox import CaseDatabase

PLACEMENT = _object(
    ad_variant_id=TEXT,
    scope_id=TEXT,
    spend_usd={"type": "number"},
    outcomes=MAYBE_NUMBER,
    outcome_status=TEXT,
    primary_value=MAYBE_NUMBER,
    secondary_value=MAYBE_NUMBER,
    secondary_status=TEXT,
    meets_limit=MAYBE_FLAG,
    room_usd=MAYBE_NUMBER,
    source_ids=_array(TEXT),
)
ANALYSIS = _object(placements=_array(PLACEMENT), notes=_array(TEXT))
CRITIQUE = _object(issues=_array(TEXT))
ANALYST_TOOLS = [
    tool(
        "query",
        "One read-only SQLite SELECT over this case's records; do every sum and ratio in SQL.",
        _object(sql=TEXT),
    ),
    tool("submit", "Submit the analysis of every eligible client placement.", ANALYSIS),
]


def analyse(session: Session, records: dict[str, Any]) -> dict[str, Any]:
    database = CaseDatabase(records)
    session = replace(session, model=model("analyst"))
    opening = (
        "Compute, for every eligible client placement that delivered, the figures a planner needs. "
        "Query before you answer.\n"
        f"REQUEST: {json.dumps(records['request'])}\nTABLES:\n{database.schema()}"
    )

    def run(_name: str, arguments: dict[str, Any]) -> str:
        return database.query(arguments["sql"])

    with closing(database.db):
        return until_submitted(session, opening, Kit(ANALYST_TOOLS, run))


def _brief(records: dict[str, Any]) -> dict[str, Any]:
    keys = ("request", "brief", "scopes", "ads", "ad_limits", "ab_tests", "video_segments")
    return {k: records[k] for k in keys}


class Pipeline:
    """One instance per run; analysis and creative notes are kept for the repair turn."""

    def __init__(self) -> None:
        self.memo: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()

    def _stages(self, job: Job, records: dict[str, Any], session: Session) -> dict[str, Any]:
        case_id = job.task.request["case_id"]
        with self.lock:
            found = self.memo.get(case_id)
        if found is None:
            found = {
                "stated_limits": [x.model_dump() for x in job.form.limits],
                "analysis": analyse(session, records),
                "creative_notes": creative.notes(session, records),
            }
            with self.lock:
                self.memo[case_id] = found
        return found

    def __call__(self, job: Job) -> dict[str, Any]:
        records = case_file(job.task.request, job.task.evidence, job.task.root)
        session = replace(job.session, system=PLAN_RULES)
        handed = {**_brief(records), **self._stages(job, records, session)}
        if job.feedback:
            handed["your_previous_plan"] = job.feedback.previous
            handed["rules_it_broke"] = job.feedback.violations
        planner = replace(session, model=model("planner"))
        prompt = "Write the plan.\n" + json.dumps(handed, default=str)
        draft = planner.ask("plan", prompt, PLAN_SCHEMA)
        issues = self._criticise(session, handed, draft)
        if issues:
            redo = {"draft": draft, "critic_found": issues}
            prompt = f"{prompt}\nRevise the draft where the critic is right.\n{json.dumps(redo)}"
            draft = planner.ask("revise", prompt, PLAN_SCHEMA)
        return draft

    def _criticise(
        self, session: Session, handed: dict[str, Any], draft: dict[str, Any]
    ) -> list[str]:
        critic = replace(session, model=model("critic"))
        prompt = (
            "You are the critic. List only concrete errors in the draft: a broken rule, a figure "
            "that disagrees with the analysis or records, a wrong arm, or a rationale that "
            "contradicts the amounts. Empty list if there are none.\n"
            + json.dumps({**handed, "draft": draft}, default=str)
        )
        issues = [str(x) for x in critic.ask("critic", prompt, CRITIQUE)["issues"]]
        session.checked("critic", issues)
        return issues
