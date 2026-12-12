"""A3, a state graph over a shared Neo4j graph. Each state uses its own model.

load (code) -> read (small model: the stated limits) -> look (vision model) -> plan (strong model,
queries the graph) -> criticise (a different model) -> revise -> end. Every state writes what it
finds into the graph, and later states read it from there.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

import creative
from evidence import case_file
from job import Job
from llm import Session
from loop import Kit, tool, until_submitted
from plan import PLAN_SCHEMA, TEXT, _array, _object
from prompts import PLAN_RULES
from settings import model
from store import SCHEMA_HINT, Store, exclusive

END = "end"
CRITIQUE = _object(issues=_array(TEXT))
TOOLS = [
    tool("cypher", "One read-only Cypher query over this case's graph.", _object(query=TEXT)),
    tool("submit", "Submit the final plan.", PLAN_SCHEMA),
]


@dataclass
class State:
    job: Job
    records: dict[str, Any]
    session: Session
    draft: dict[str, Any] = field(default_factory=dict)


class Graph:
    """One database, so one case at a time."""

    def __init__(self, store: Store | None = None) -> None:
        self.given = store
        self.lock = threading.Lock()

    @property
    def store(self) -> Store:
        if self.given is None:
            self.given = Store()
        return self.given

    def nodes(self) -> dict[str, Callable[[State], str]]:
        return {
            "load": self.load,
            "read": self.read,
            "look": self.look,
            "plan": self.plan,
            "criticise": self.criticise,
            "revise": self.plan,
        }

    def __call__(self, job: Job) -> dict[str, Any]:
        records = case_file(job.task.request, job.task.evidence, job.task.root)
        state = State(job, records, replace(job.session, system=PLAN_RULES))
        with self.lock, exclusive():
            nodes, name = self.nodes(), "load"
            while name != END:
                after = nodes[name](state)
                name = END if name == "revise" else after
        return state.draft

    def load(self, state: State) -> str:
        self.store.load(state.records)
        return "read"

    def read(self, state: State) -> str:
        rows = [x.model_dump() for x in state.job.form.limits]
        self.store.add("Constraint", rows)
        return "look"

    def look(self, state: State) -> str:
        self.store.add_elements(creative.notes(state.session, state.records))
        return "plan"

    def plan(self, state: State) -> str:
        planner = replace(state.session, model=model("planner"))
        opening = (
            f"REQUEST: {json.dumps(state.records['request'])}\nBRIEF:\n{state.records['brief']}\n"
            f"{SCHEMA_HINT}\nQuery the graph, including Constraint, Element and Issue nodes, "
            "then submit."
        )
        feedback = state.job.feedback
        if feedback:
            opening += f"\nYour previous plan: {json.dumps(feedback.previous)}"
            opening += f"\nIt broke these rules: {json.dumps(feedback.violations)}"
        if state.draft:
            opening += f"\nRevise this draft using the Issue nodes: {json.dumps(state.draft)}"

        def run(_name: str, arguments: dict[str, Any]) -> str:
            return self.store.query(arguments["query"])

        state.draft = until_submitted(planner, opening, Kit(TOOLS, run))
        return "criticise"

    def criticise(self, state: State) -> str:
        critic = replace(state.session, model=model("critic"))
        seen = self.store.query(
            "MATCH (n) WHERE NOT n:Issue RETURN labels(n)[0] AS label, properties(n) AS values "
            "ORDER BY label LIMIT 61"
        )
        results = self.store.query(
            "MATCH (p:Placement)-[:DELIVERED]->(d:Delivery) OPTIONAL MATCH (d)-[:OUTCOME]->(o) "
            "OPTIONAL MATCH (d)-[:SECONDARY]->(s) RETURN p.scope_id, p.eligible, d.ad_id, "
            "d.delivery_id, d.spend_usd, collect(DISTINCT properties(o)) AS outcomes, "
            "collect(DISTINCT properties(s)) AS secondary"
        )
        prompt = (
            "You are the critic. List only concrete errors in the draft: a broken rule, a wrong "
            "figure, a wrong arm, or a rationale that contradicts the amounts. Empty list if "
            f"none.\nREQUEST: {json.dumps(state.records['request'])}\nDELIVERIES: {results}\n"
            f"NODES: {seen}\nDRAFT: {json.dumps(state.draft)}"
        )
        issues = [str(x) for x in critic.ask("critic", prompt, CRITIQUE)["issues"]]
        state.session.checked("critic", issues)
        if not issues:
            return END
        self.store.add("Issue", [{"text": x} for x in issues])
        return "revise"
