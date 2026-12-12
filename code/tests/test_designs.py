import fcntl
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import casefolder
import creative
import pytest
import store as store_module
from data import DATASET, load_cases, read_csv
from evidence import Evidence, case_file
from form import ConstraintForm
from freehand import record
from graph import Graph
from job import Feedback, Job
from llm import Session, Trace
from pipeline import Pipeline
from plan import shape_problems
from store import Store
from task import Task

from budget import Meter

REQUESTS = DATASET / "sample_marketing_requests.csv"
PLAN: dict[str, Any] = {
    "allocations": [],
    "unallocated_budget_usd": 180,
    "decision_metrics": [],
    "comparisons": [],
    "creative_recommendations": [],
    "evidence": [],
    "rationale": "nothing",
}


def task() -> Task:
    return Task(load_cases(REQUESTS)["case_01"], read_csv(REQUESTS)["case_01"], Evidence())


def call(name: str, arguments: dict[str, Any]) -> Any:
    return SimpleNamespace(
        type="function_call", name=name, arguments=json.dumps(arguments), call_id=name
    )


class Scripted:
    """Answers by what is asked for: a tool round then submit, or a named JSON shape."""

    def __init__(self, shapes: dict[str, Any], steps: list[Any]) -> None:
        self.shapes, self.steps, self.asked = shapes, steps, []  # type: ignore[var-annotated]
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **request: Any) -> Any:
        details = SimpleNamespace(cached_tokens=0)
        usage = SimpleNamespace(input_tokens=10, output_tokens=10, input_tokens_details=details)
        if "tools" in request:
            self.asked.append("tool")
            return SimpleNamespace(usage=usage, output=[self.steps.pop(0)], output_text="")
        name = request["text"]["format"]["name"]
        self.asked.append(name)
        return SimpleNamespace(usage=usage, output=[], output_text=json.dumps(self.shapes[name]))


def session(tmp_path: Path, client: Any) -> Session:
    meter = Meter("bakeoff", "test", tmp_path / "spend.jsonl")
    return Session(client, meter, Trace(tmp_path / "t.jsonl"), "gpt-6-luna", "low", "case_01")


def events(tmp_path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (tmp_path / "t.jsonl").read_text().splitlines()]


def test_pipeline_queries_plans_is_criticised_and_reuses_its_analysis_on_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(creative, "notes", lambda *_: {})
    sql = {"sql": "select delivery_id from deliveries"}
    steps = [call("query", sql), call("submit", {"placements": [], "notes": []})]
    client = Scripted({"plan": PLAN, "critic": {"issues": []}}, steps)
    design = Pipeline()
    job = Job(task(), session(tmp_path, client), ConstraintForm(limits=[]))
    assert design(job) == PLAN
    assert design(Job(job.task, job.session, job.form, Feedback(PLAN, ["budget"]))) == PLAN
    assert client.asked == ["tool", "tool", "plan", "critic", "plan", "critic"]
    seen = events(tmp_path)
    assert any(e.get("kind") == "tool" and "delivery_" in e["output"] for e in seen)
    assert any(e.get("kind") == "check" for e in seen)


def test_the_freehand_folder_holds_only_gated_records_and_no_answers(tmp_path: Path) -> None:
    mine = task()
    folder = tmp_path / "work"
    seen = {"ad_12": {"elements": [], "hook": "a phone", "cta": "Order now"}}
    casefolder.build(folder, case_file(mine.request, mine.evidence), seen)
    assert not list(folder.rglob("*sample_output*"))
    with closing(sqlite3.connect(folder / "case.sqlite")) as db:
        for table in ("outcome_reports", "secondary_reports", "ad_limits"):
            late = db.execute(
                f"select count(*) from {table} where reported_on > ?",  # noqa: S608
                [mine.request["as_of"]],
            ).fetchone()
            assert late == (0,)
    assert json.loads((folder / "creatives.json").read_text()) == seen
    assert not list(folder.rglob("*.jpg"))
    assert (folder / "schema.json").exists()


def test_the_freehand_event_log_becomes_the_same_trace_rows(tmp_path: Path) -> None:
    lines = [
        {"type": "tool_start", "name": "bash", "args": {"command": "cat x"}},
        {"type": "tool_end", "name": "bash", "result": "delivery_1"},
        {"type": "tool_start", "name": "view_image", "args": {"path": "media/ad_12/a.jpg"}},
        {"type": "tool_end", "name": "view_image", "result": "attached"},
        {"type": "result", "status": "done", "usage": {"cost_usd": 0.02}},
    ]
    cost = record(session(tmp_path, None), "\n".join(json.dumps(x) for x in lines))
    assert cost == 0.02
    tools = [e for e in events(tmp_path) if e.get("kind") == "tool"]
    assert [e["tool"] for e in tools] == ["bash", "view_image"]
    assert "delivery_1" in tools[0]["output"]
    assert "ad_12" in tools[1]["output"]


def test_a_plan_of_the_wrong_shape_is_named() -> None:
    assert shape_problems(PLAN) == []
    assert shape_problems({**PLAN, "allocations": [{"ad_variant_id": "ad_1"}]})
    assert shape_problems({k: v for k, v in PLAN.items() if k != "evidence"})
    assert shape_problems({**PLAN, "unallocated_budget_usd": "180"})


def neo4j() -> Store:
    try:
        return Store()
    except Exception as error:  # noqa: BLE001  # integration test: needs the local container
        pytest.skip(f"Neo4j is not running: {type(error).__name__}")


def test_the_graph_holds_one_case_and_refuses_writes() -> None:
    store = neo4j()
    with store_module.exclusive():
        mine = task()
        records = case_file(mine.request, mine.evidence)
        store.load(records)
        found = json.loads(store.query("MATCH (d:Delivery)-[:SHOWED]->(:Ad) RETURN count(d) AS n"))
        assert found == [{"n": len(records["deliveries"])}]
        assert "rejected" in store.query("CREATE (x:Leak) RETURN x")
        other = case_file(read_csv(REQUESTS)["case_02"], mine.evidence)
        store.load(other)
        assert json.loads(store.query("MATCH (c:Case) RETURN c.case_id AS id")) == [
            {"id": "case_02"}
        ]
        store.close()


def test_the_graph_design_writes_each_state_to_the_graph_and_revises_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(creative, "notes", lambda *_: {})
    store = neo4j()
    steps = [
        call("cypher", {"query": "MATCH (d:Delivery) RETURN d.delivery_id"}),
        call("submit", PLAN),
        call("cypher", {"query": "MATCH (i:Issue) RETURN i.text"}),
        call("submit", PLAN),
    ]
    client = Scripted({"critic": {"issues": ["wrong total"]}}, steps)
    job = Job(task(), session(tmp_path, client), ConstraintForm(limits=[]))
    assert Graph(store)(job) == PLAN
    assert client.asked == ["tool", "tool", "critic", "tool", "tool"]
    outputs = [e["output"] for e in events(tmp_path) if e.get("kind") == "tool"]
    assert "wrong total" in outputs[-1]
    store.close()


def test_the_graph_design_holds_the_database_against_other_processes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "LOCK_FILE", tmp_path / "lock")
    refused: list[bool] = []

    def probe(_state: Any) -> str:
        with (tmp_path / "lock").open("w") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                refused.append(False)
            except BlockingIOError:
                refused.append(True)
        return "end"

    graph = Graph()
    monkeypatch.setattr(graph, "nodes", lambda: {"load": probe})
    graph(Job(task(), session(tmp_path, None), ConstraintForm(limits=[])))
    assert refused == [True]
