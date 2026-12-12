"""The model plans and code only verifies: a design that fails twice leaves a visible empty row."""

import ast
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from data import DATASET, load_cases, read_csv
from decide import decide
from evidence import Evidence
from form import ConstraintForm
from job import Job
from llm import Session, Trace
from task import Task

from budget import BudgetExceededError

AGENT = Path(__file__).resolve().parents[1] / "agent"
REQUESTS = DATASET / "sample_marketing_requests.csv"
CLEAR_FORM = ConstraintForm(limits=[])
RULE_BREAKERS = ("baseline", "allocate", "directives")


def task() -> Task:
    return Task(load_cases(REQUESTS)["case_01"], read_csv(REQUESTS)["case_01"], Evidence())


def session(tmp_path: Path) -> Session:
    meter: Any = SimpleNamespace()
    return Session(SimpleNamespace(), meter, Trace(tmp_path / "t.jsonl"), "gpt-6-luna", "low", "x")


def job(tmp_path: Path) -> Job:
    return Job(task(), session(tmp_path), CLEAR_FORM)


def over_budget(_: Job) -> dict[str, Any]:
    ad = next(iter(task().case.ads))
    scope = next(iter(task().case.scopes))
    return {
        "allocations": [
            {"ad_variant_id": ad, "scope": {"scope_id": scope}, "allocation_usd": 10**6}
        ],
        "unallocated_budget_usd": 0,
        "decision_metrics": [],
        "comparisons": [],
        "creative_recommendations": [],
        "evidence": [],
        "rationale": "spend it all",
    }


def test_a_design_that_fails_twice_leaves_a_not_decided_row(tmp_path: Path) -> None:
    calls: list[Any] = []

    def design(job: Job) -> dict[str, Any]:
        calls.append(job.feedback)
        return over_budget(job)

    row = decide(design, job(tmp_path))
    assert len(calls) == 2
    assert calls[0] is None
    assert calls[1] is not None
    assert json.loads(row["allocations_json"]) == []
    assert float(row["unallocated_budget_usd"]) == float(task().request["budget_usd"])
    assert row["rationale"].lower().startswith("not decided")
    assert "budget" in row["rationale"]


def test_a_design_that_raises_twice_also_leaves_a_not_decided_row(tmp_path: Path) -> None:
    def design(_: Job) -> dict[str, Any]:
        raise ValueError("bad model output")

    row = decide(design, job(tmp_path))
    assert json.loads(row["allocations_json"]) == []
    assert "not decided" in row["rationale"].lower()


def test_running_out_of_budget_is_not_swallowed(tmp_path: Path) -> None:
    def design(_: Job) -> dict[str, Any]:
        raise BudgetExceededError("cap")

    with pytest.raises(BudgetExceededError):
        decide(design, job(tmp_path))


def imported(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize("path", sorted(AGENT.glob("*.py")), ids=lambda p: p.name)
def test_nothing_in_the_agent_imports_a_rules_only_planner(path: Path) -> None:
    assert not imported(path) & set(RULE_BREAKERS)


def test_the_rules_only_planner_files_are_gone() -> None:
    assert not [n for n in RULE_BREAKERS if (AGENT / f"{n}.py").exists()]
