"""Every step of a case and its scores must land in one Langfuse trace."""

from pathlib import Path
from typing import Any

import observe
import pytest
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
