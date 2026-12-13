"""Audit E: every offline score part must be able to fall below 1.0 on a planted input."""

import json

import comparisons
import pytest
from layers import l2_verifiable
from test_fixes import full


def _row(cid: str, *, credited: bool) -> dict[str, str]:
    rec = {"ad_variant_id": None, "element": "opening", "proposed_change": "x", "source_id": cid}
    entry = {"status": "analyzed", "comparison_id": cid, "arms": [], "varied": [], "held_fixed": []}
    return {
        "comparisons_json": json.dumps([entry]),
        "creative_recommendations_json": json.dumps([rec] if credited else []),
    }


def test_comparison_credit_falls_when_a_credit_rests_on_an_invalid_comparison(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task = full("case_52")
    cid = next(t["comparison_id"] for t in task.evidence.tests)
    monkeypatch.setattr(
        comparisons, "verdict", lambda *_: comparisons.Verdict(valid=False, reasons=("pending",))
    )
    assert l2_verifiable.comparison_credit(task, _row(cid, credited=True)) == 0.0
    assert l2_verifiable.comparison_credit(task, _row(cid, credited=False)) == 1.0
    monkeypatch.setattr(
        comparisons, "verdict", lambda *_: comparisons.Verdict(valid=True, reasons=())
    )
    assert l2_verifiable.comparison_credit(task, _row(cid, credited=True)) == 1.0


def test_comparison_ids_part_falls_on_an_unknown_comparison() -> None:
    task = full("case_52")
    assert l2_verifiable.comparisons_valid(task, _row("ab-test_none", credited=False)) == 0.0
