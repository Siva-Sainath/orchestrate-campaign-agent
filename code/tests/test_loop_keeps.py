"""The improvement loop may only ever replace a verified plan with a better verified plan."""

from types import SimpleNamespace
from typing import Any

import pytest
import rsi
from job import Job


def job() -> Job:
    trace = SimpleNamespace(write=lambda *_: None)
    task: Any = SimpleNamespace(request={"case_id": "c"})
    session: Any = SimpleNamespace(trace=trace, case_id="c")
    return Job(task, session, None)  # type: ignore[arg-type]


def plan(name: str) -> dict[str, Any]:
    keys = ("allocations", "decision_metrics", "creative_recommendations", "comparisons")
    return {**{k: [] for k in keys}, "evidence": [], "unallocated_budget_usd": 1, "rationale": name}


def looped(monkeypatch: pytest.MonkeyPatch, answers: list[Any], found: dict[str, int]) -> str:
    def design(_job: Job) -> dict[str, Any]:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return plan(answer)

    monkeypatch.setattr(rsi, "verify", lambda *_: [])
    monkeypatch.setattr(rsi, "problems", lambda _j, row: ["x"] * found[row["rationale"]])
    return str(rsi.looped(design, 3)(job())["rationale"])


def test_a_crash_while_revising_keeps_the_verified_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    assert looped(monkeypatch, ["first", RuntimeError("cost cap")], {"first": 2}) == "first"


def test_a_revision_with_no_fewer_findings_is_refused_and_stops_the_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers = ["first", "second", "third"]
    assert looped(monkeypatch, answers, {"first": 2, "second": 2, "third": 0}) == "first"
    assert answers == ["third"]


def test_a_better_revision_is_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    assert looped(monkeypatch, ["first", "second"], {"first": 2, "second": 0}) == "second"
