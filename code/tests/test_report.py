"""The two reports are generated from a trace and a CSV, and the trace copy masks private data."""

import json
from pathlib import Path
from typing import Any

import report
from data import DATASET

CASE = "case_36"


def model_call(stage: str, model: str, usd: float) -> dict[str, Any]:
    return {
        "case": CASE,
        "stage": stage,
        "model": model,
        "in": 1000,
        "cached": 200,
        "out": 100,
        "usd": usd,
    }


def trace() -> list[dict[str, Any]]:
    finding = {"severity": "performance", "check_id": "low_sample", "observed": "thin | result"}
    return [
        model_call("form0", "gpt-6-luna", 0.001),
        model_call("round0.step0", "gpt-6.1-terra", 0.01),
        model_call("recommender", "gpt-6-luna", 0.002),
        {"case": CASE, "stage": "tool", "tool": "get_evidence"},
        {"case": CASE, "stage": "review", "turn": 0, "findings": [finding], "advice": None},
        {"case": CASE, "stage": "kept", "turn": 0},
        {"case": CASE, "stage": "done"},
    ]


def test_usage_report_counts_calls_tokens_and_averages_from_the_trace(tmp_path: Path) -> None:
    text = report.usage_report(trace(), "a" * 64, tmp_path / "none.jsonl")
    assert "| gpt-6-luna | OpenAI | 2 | 2000 | 400 | 200 | 0.0030 |" in text
    assert "| gpt-6.1-terra | OpenAI | 1 | 1000 | 200 | 100 | 0.0100 |" in text
    assert "limit reader" in text
    assert "advisor" in text
    assert "Requests in the run: 1." in text
    assert "Average tokens per request: 3300" in text
    assert "a" * 64 in text


def test_evaluation_report_gives_one_verdict_per_case_with_first_and_final() -> None:
    row = {
        "case_id": CASE,
        "allocations_json": "[]",
        "unallocated_budget_usd": "125",
        "decision_metrics_json": "[]",
        "creative_recommendations_json": "[]",
        "comparisons_json": "[]",
        "evidence_refs_json": "[]",
        "rationale": "x",
    }
    text = report.evaluation_report(trace(), {CASE: row}, DATASET)
    line = next(x for x in text.splitlines() if x.startswith(f"| {CASE} |"))
    assert "PASS-OPEN" in line
    assert "0/1/0 | 0/1/0" in line
    assert "thin / result" in line  # a pipe in a reason cannot break the table


def test_the_staged_trace_masks_the_home_path_and_email_and_is_hashed(tmp_path: Path) -> None:
    source = tmp_path / "t.jsonl"
    source.write_text(json.dumps({"at": f"{Path.home()}/x me@example.com"}) + "\n")
    sha = report.stage_copy(source, tmp_path / "out" / "c.jsonl")
    copy = (tmp_path / "out" / "c.jsonl").read_text()
    assert str(Path.home()) not in copy
    assert "me@example.com" not in copy
    assert len(sha) == 64
