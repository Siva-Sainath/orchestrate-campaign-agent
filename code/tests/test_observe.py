"""Every step of a case and its scores must land in one Langfuse trace."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import observe
import pytest
from freehand import record
from llm import Trace


class Fake:
    def __init__(self) -> None:
        self.traces: list[str] = []

    def start_observation(self, **fields: Any) -> Any:
        self.traces.append(fields["trace_context"]["trace_id"])
        return type("Span", (), {"end": lambda _self: None})()

    def create_score(self, **fields: Any) -> None:
        self.traces.append(fields["trace_id"])


def test_one_case_of_one_run_is_one_trace(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = Fake()
    monkeypatch.setattr(observe, "client", lambda: fake)
    trace = Trace(tmp_path / "run.trace.jsonl")
    trace.write({"case": "case_01", "stage": "form0"})
    trace.write({"case": "case_01", "stage": "not_decided", "why": ["x"]})
    observe.score(f"{trace.run}:case_01", "l1", 1.0)
    assert len(fake.traces) == 3
    assert len(set(fake.traces)) == 1


def test_the_shell_agents_spend_reaches_langfuse_with_its_model_and_cost(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sent: list[dict[str, Any]] = []

    class Seen(Fake):
        def start_observation(self, **fields: Any) -> Any:
            sent.append(fields)
            return super().start_observation(**fields)

    monkeypatch.setattr(observe, "client", Seen)
    usage = {"input_tokens": 100, "cached_tokens": 40, "output_tokens": 10, "cost_usd": 0.06}
    session: Any = SimpleNamespace(case_id="case_01", trace=Trace(tmp_path / "r.trace.jsonl"))
    record(session, json.dumps({"type": "result", "usage": usage, "status": "done"}))
    assert sent[0]["cost_details"] == {"total": 0.06}
    assert sent[0]["usage_details"] == {"input": 100, "cached": 40, "output": 10}
