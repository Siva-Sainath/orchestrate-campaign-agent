"""The loop with a scripted model: findings must be answered, the best round is kept."""

import json
from pathlib import Path
from typing import Any

import harness
import pytest
from form import ConstraintForm
from test_harness import LOOK, call, run, second_reports, submission, task
from tools import Toolbox


def funded_ids() -> str:
    box = Toolbox(task(), ConstraintForm(limits=[]))
    box.run("plan_allocation", {"exclude": [], "disputed": []})
    return " ".join(x.ad_id for x in box.allocations["alloc_1"].lines)


def text(tag: str) -> str:
    return f"{tag}: fund {funded_ids()} as the cheapest passing placements."


def plan(tag: str, **more: Any) -> list[Any]:
    return [call("submit_plan", {**submission(text(tag), "alloc_1"), **more})]


def reply(finding_id: str, *, adopted: bool, cites: list[str]) -> dict[str, Any]:
    return {
        "recommendation_id": finding_id,
        "adopted": adopted,
        "reason": "because",
        "cites": cites,
    }


def findings(log: Path, turn: int) -> list[dict[str, Any]]:
    rows = [json.loads(x) for x in log.read_text().splitlines()]
    return next(r["findings"] for r in rows if r.get("stage") == "review" and r.get("turn") == turn)


def thin(tag: str) -> list[Any]:
    """A draft with no evidence list: passes the hard checks, leaves performance findings."""
    return plan(tag, evidence=[])


def test_a_performance_finding_left_unanswered_fails_the_next_round(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    row = run(monkeypatch, tmp_path, [LOOK, thin("first"), thin("second")])
    assert row["rationale"].startswith("first")  # round 1 had a hard finding, round 0 is kept
    second = findings(tmp_path / "t.jsonl", 1)
    assert any(f["check_id"] == "finding_answered" and f["severity"] == "hard" for f in second)


def test_a_keep_without_a_record_id_fails_and_with_one_passes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first = run(monkeypatch, tmp_path, [LOOK, thin("first"), thin("again")])
    ids = [f["finding_id"] for f in findings(tmp_path / "t.jsonl", 0) if f["severity"] != "advice"]
    assert ids
    empty = [reply(i, adopted=False, cites=[]) for i in ids]
    cited = [reply(i, adopted=False, cites=["scope_29"]) for i in ids]
    (tmp_path / "t.jsonl").unlink()
    row = run(
        monkeypatch, tmp_path, [LOOK, thin("first"), plan("second", evidence=[], responses=empty)]
    )
    assert row["rationale"].startswith("first")
    assert any(
        f["check_id"] == "finding_answered" and "kept without" in f["observed"]
        for f in findings(tmp_path / "t.jsonl", 1)
    )
    (tmp_path / "t.jsonl").unlink()
    run(monkeypatch, tmp_path, [LOOK, thin("first"), plan("second", evidence=[], responses=cited)])
    assert not any(f["check_id"] == "finding_answered" for f in findings(tmp_path / "t.jsonl", 1))
    assert first["rationale"].startswith("first")


def test_the_round_that_leaves_fewer_performance_findings_is_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    better = plan("second", evidence=second_reports())
    row = run(monkeypatch, tmp_path, [LOOK, thin("first"), better])
    assert row["rationale"].startswith("second")


def test_a_repeated_hard_finding_stops_the_loop_and_asks_for_a_conservative_plan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    short = [call("plan_allocation", {"exclude": [], "disputed": []})]
    bad = [call("submit_plan", submission("x"))]
    good = [LOOK, plan("conservative", evidence=second_reports())]
    row = run(monkeypatch, tmp_path, [short, bad, bad, *good])
    assert row["rationale"].startswith("conservative")


def test_a_dispute_cannot_hide_a_failed_check() -> None:
    from form import FormLimit  # noqa: PLC0415

    ad, scope = next((r.ad, r.scope) for r in task().evidence.results(task().request))
    ban = FormLimit(
        kind="exclude",
        amount=None,
        ad_ids=[ad],
        scope_ids=[scope],
        source="limit_note",
        quote="no",
    )
    box = Toolbox(task(), ConstraintForm(limits=[ban]))
    out = json.loads(
        box.run(
            "plan_allocation", {"exclude": [], "disputed": [{"stated_limit": 0, "reason": "y"}]}
        )
    )
    assert out["code"] == "not_disputable"
    assert not box.allocations
    assert harness.MAX_ROUNDS == 2
