"""The agent loop with a scripted model: tools answer, checks find faults, the best plan is kept."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import creative_fields
import harness
import pytest
from data import DATASET, load_cases, read_csv
from evidence import Evidence
from form import ConstraintForm, FormLimit
from llm import Session, Trace
from models import Advice, Allocation
from task import Task
from tools import Toolbox

REQUESTS = DATASET / "sample_marketing_requests.csv"


def task(case_id: str = "case_01") -> Task:
    return Task(load_cases(REQUESTS)[case_id], read_csv(REQUESTS)[case_id], Evidence())


def call(name: str, arguments: dict[str, Any]) -> Any:
    return SimpleNamespace(
        type="function_call", name=name, arguments=json.dumps(arguments), call_id=name
    )


def second_reports() -> list[dict[str, str]]:
    """The secondary report ids behind every result, so the plan cites its second metric."""
    ids = {s for r in task().evidence.results(task().request) for s in r.sources}
    return [
        {"source_id": s, "detail": "second metric"}
        for s in sorted(ids)
        if s.startswith("secondary")
    ]


def submission(rationale: str, allocation: str = "alloc_1") -> dict[str, Any]:
    return {
        "allocation_id": allocation,
        "creative_recommendations": [],
        "comparisons": [],
        "evidence": second_reports(),
        "rationale": rationale,
        "responses": [],
    }


class Scripted:
    """Each call pops the next list of tool calls."""

    def __init__(self, turns: list[list[Any]]) -> None:
        self.turns = turns

    def call(self, _stage: str, _items: list[Any], **_options: Any) -> Any:
        return SimpleNamespace(output=self.turns.pop(0))


def run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, turns: list[list[Any]]) -> dict[str, str]:
    fake: Any = SimpleNamespace()
    session = Session(fake, fake, Trace(tmp_path / "t.jsonl"), "m", "low", "case_01")
    script = Scripted(turns)
    monkeypatch.setattr(Session, "call", lambda _self, *a, **k: script.call(*a, **k))
    monkeypatch.setattr(harness, "advise", lambda *_: Advice(recommendations=[], grounding_score=8))
    monkeypatch.setattr(creative_fields, "fields", lambda _ad: None)
    return harness.solve_case(task(), session, ConstraintForm(limits=[]))


LOOK = [
    call("get_evidence", {}),
    call("resolve_reports", {}),
    call("plan_allocation", {"exclude": [], "disputed": []}),
]


def test_a_clean_draft_is_written_with_solver_money(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    box = Toolbox(task(), ConstraintForm(limits=[]))
    json.loads(box.run("plan_allocation", {"exclude": [], "disputed": []}))
    funded = " ".join(x.ad_id for x in box.allocations["alloc_1"].lines)
    row = run(
        monkeypatch,
        tmp_path,
        [
            LOOK,
            [call("submit_plan", submission(f"Fund {funded} as the cheapest passing placements."))],
        ],
    )
    money = sum(a["allocation_usd"] for a in json.loads(row["allocations_json"]))
    assert money + int(row["unallocated_budget_usd"]) == float(
        read_csv(REQUESTS)["case_01"]["budget_usd"]
    )


def test_a_draft_that_skipped_the_evidence_is_sent_back_and_the_fix_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    box = Toolbox(task(), ConstraintForm(limits=[]))
    box.run("plan_allocation", {"exclude": [], "disputed": []})
    funded = " ".join(x.ad_id for x in box.allocations["alloc_1"].lines)
    text = f"Fund {funded} as the cheapest passing placements."
    lazy = [
        [call("plan_allocation", {"exclude": [], "disputed": []})],
        [call("submit_plan", submission(text))],
    ]
    fixed = [LOOK, [call("submit_plan", submission(text, "alloc_2"))]]
    row = run(monkeypatch, tmp_path, lazy + fixed)
    assert text in row["rationale"]
    log = (tmp_path / "t.jsonl").read_text()
    assert '"evidence_retrieved"' in log


def test_a_case_that_never_passes_raises_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    short = [
        [call("plan_allocation", {"exclude": [], "disputed": []})],
        [call("submit_plan", submission("x"))],
    ]
    with pytest.raises(harness.CaseFailedError):
        run(monkeypatch, tmp_path, short * 5)


def test_unknown_allocation_and_unknown_sources_are_refused() -> None:
    box = Toolbox(task(), ConstraintForm(limits=[]))
    assert json.loads(box.run("submit_plan", submission("x" * 50)))["code"] == "unknown_allocation"
    box.run("plan_allocation", {"exclude": [], "disputed": []})
    bad = {
        **submission("x" * 50),
        "evidence": [{"source_id": "report_999999", "detail": "made up"}],
    }
    assert json.loads(box.run("submit_plan", bad))["code"] == "unknown_source"


def test_a_tool_outside_the_list_is_refused() -> None:
    box = Toolbox(task(), ConstraintForm(limits=[]))
    assert json.loads(box.run("run_shell", {"cmd": "ls"}))["code"] == "unknown_tool"


def test_the_agent_cannot_pass_an_amount_to_the_solver() -> None:
    box = Toolbox(task(), ConstraintForm(limits=[]))
    answer = json.loads(box.run("plan_allocation", {"exclude": [], "disputed": [], "amount": 100}))
    assert answer["code"] == "bad_arguments"


def test_every_tool_schema_is_strict() -> None:
    for spec in Toolbox(task(), ConstraintForm(limits=[])).openai_tools():

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                if node.get("type") == "object" and "properties" in node:
                    assert node["additionalProperties"] is False
                    assert set(node["required"]) == set(node["properties"])
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(spec["parameters"])


def test_a_misread_stated_limit_can_be_disputed_but_not_one_that_does_not_exist() -> None:
    ad, scope = next((r.ad, r.scope) for r in task().evidence.results(task().request))
    cap = FormLimit(
        kind="placement_cap",
        amount=1,
        ad_ids=[ad],
        scope_ids=[scope],
        source="question",
        quote="$1 per arm",
    )
    box = Toolbox(task(), ConstraintForm(limits=[cap]))
    capped = Allocation.model_validate_json(
        box.run("plan_allocation", {"exclude": [], "disputed": []})
    )
    freed = Allocation.model_validate_json(
        box.run(
            "plan_allocation",
            {"exclude": [], "disputed": [{"stated_limit": 0, "reason": "a test price"}]},
        )
    )
    assert sum(x.allocation_usd for x in freed.lines) >= sum(x.allocation_usd for x in capped.lines)
    assert box.forms[freed.allocation_id].limits == []
    bad = json.loads(
        box.run(
            "plan_allocation", {"exclude": [], "disputed": [{"stated_limit": 5, "reason": "x"}]}
        )
    )
    assert bad["code"] == "unknown_limit"
