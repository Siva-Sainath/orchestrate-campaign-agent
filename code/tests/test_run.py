"""A run must survive a failing case: finished rows are kept and nothing partial is submitted."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import run
from data import DATASET, read_csv
from form import ConstraintForm
from plan import to_row

REQUESTS = DATASET / "sample_marketing_requests.csv"


def design(job: Any) -> dict[str, Any]:
    return {
        "allocations": [],
        "unallocated_budget_usd": float(job.task.request["budget_usd"]),
        "decision_metrics": [],
        "comparisons": [],
        "creative_recommendations": [],
        "evidence": [],
        "rationale": "nothing",
    }


def go(monkeypatch: pytest.MonkeyPatch, out: Path, broken: str, *extra: str) -> int:
    def fill(session: Any, _records: Any) -> ConstraintForm:
        if session.case_id == broken:
            raise ConnectionError("model unreachable")
        return ConstraintForm(limits=[])

    monkeypatch.setenv("OPENAI_API_KEY", "not-a-key")
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.setattr(run, "load_dotenv", lambda *_: None)
    monkeypatch.setattr(run, "fill", fill)
    monkeypatch.setattr(
        run,
        "solve_case",
        lambda task, _s, _f: to_row(task.request["case_id"], design(SimpleNamespace(task=task))),
    )
    argv = ["main.py", "--bucket", "bakeoff", "--requests", str(REQUESTS), "--out", str(out)]
    argv += ["--case", "case_01", "--case", "case_02", *extra]
    monkeypatch.setattr("sys.argv", argv)
    return run.main()


def test_a_failed_case_keeps_the_others_and_resume_finishes_only_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    out = tmp_path / "output.csv"
    assert go(monkeypatch, out, "case_02") == 1
    assert not out.exists()
    assert go(monkeypatch, out, "case_01", "--resume") == 0
    assert list(read_csv(out)) == ["case_01", "case_02"]
    assert not out.with_suffix(".rows.jsonl").exists()


def test_saved_rows_are_never_thrown_away_without_being_asked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    out = tmp_path / "output.csv"
    go(monkeypatch, out, "case_02")
    assert go(monkeypatch, out, "none") == 2
    assert go(monkeypatch, out, "none", "--fresh") == 0
