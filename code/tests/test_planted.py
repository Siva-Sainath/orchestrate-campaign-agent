"""Planted faults: each new check must catch its fault (T2) and stay quiet on the clean plan."""

from typing import Any

import comparisons
import pytest
import rulecheck
from evidence import Result
from form import ConstraintForm
from test_fixes import _funded_box, full, submission
from tools import Toolbox


def test_a_credit_given_to_an_invalid_comparison_is_hard_and_a_mention_is_performance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    box = Toolbox(full("case_52"), ConstraintForm(limits=[]))
    cid = box.records["ab_tests"][0]["comparison_id"]
    monkeypatch.setattr(
        comparisons,
        "verdict",
        lambda *_: comparisons.Verdict(valid=False, reasons=("a result is pending",)),
    )
    entry = {
        "status": "analyzed",
        "comparison_id": cid,
        "arms": [],
        "varied": [],
        "held_fixed": [],
        "finding": "f",
        "decision_rule": None,
        "estimated_cost_usd": None,
        "available_for_test_usd": None,
        "fits_budget": None,
        "fits_deadline": None,
    }
    rec = {
        "ad_variant_id": None,
        "element": "opening",
        "proposed_change": "x",
        "reference": None,
        "source_id": cid,
    }
    assert [
        f.severity for f in rulecheck.comparison_credit(box, submission(comparisons=[entry]))
    ] == ["performance"]
    credited = submission(comparisons=[entry], creative_recommendations=[rec])
    assert [f.severity for f in rulecheck.comparison_credit(box, credited)] == ["hard"]
    monkeypatch.setattr(
        comparisons, "verdict", lambda *_: comparisons.Verdict(valid=True, reasons=())
    )
    assert rulecheck.comparison_credit(box, credited) == []


def test_an_uncited_second_metric_is_a_performance_finding_and_citing_it_clears_it() -> None:
    box, _, _ = _funded_box("case_52")
    found = rulecheck.secondary_evidence(box, submission())
    assert found
    assert {f.check_id for f in found} == {"secondary_evidence"}
    ids = {s for f in found for s in f.evidence_refs}
    cited = submission(evidence=[{"source_id": s, "detail": "second metric"} for s in ids])
    assert rulecheck.secondary_evidence(box, cited) == []


def test_each_unanswered_ask_is_a_finding_and_an_answered_one_is_not() -> None:
    box, _, _ = _funded_box("case_52")
    box.form = ConstraintForm(limits=[], asks=["test_proposal", "new_creative_brief"])
    assert {f.value for f in rulecheck.asks(box, submission())} == {
        "test_proposal",
        "new_creative_brief",
    }
    proposed: dict[str, Any] = {
        "status": "proposed",
        "comparison_id": None,
        "arms": ["a", "b"],
        "varied": ["x"],
        "held_fixed": ["y"],
        "finding": None,
        "decision_rule": "switch if better",
        "estimated_cost_usd": None,
        "available_for_test_usd": None,
        "fits_budget": None,
        "fits_deadline": None,
    }
    idea = {
        "ad_variant_id": None,
        "element": "new",
        "proposed_change": "x",
        "reference": None,
        "source_id": None,
    }
    done = submission(comparisons=[proposed], creative_recommendations=[idea])
    assert rulecheck.asks(box, done) == []


def test_a_test_that_does_not_fit_is_a_performance_finding() -> None:
    raw: dict[str, Any] = {
        "comparisons": [
            {
                "status": "proposed",
                "estimated_cost_usd": 60,
                "available_for_test_usd": 30,
                "fits_budget": False,
                "fits_deadline": False,
            }
        ]
    }
    assert [f.metric for f in rulecheck.test_fit(raw)] == ["fits_budget", "fits_deadline"]
    raw["comparisons"][0].update(fits_budget=None, fits_deadline=True)
    assert rulecheck.test_fit(raw) == []


def test_idle_money_the_solver_would_place_is_flagged() -> None:
    box, _, _ = _funded_box("case_52")
    every = [
        {"ad_id": r.ad, "scope_id": r.scope, "reason": "no"}
        for r in box.task.evidence.results(box.task.request)
    ]
    box.run("plan_allocation", {"exclude": every, "disputed": []})
    found = rulecheck.performance(box, submission("alloc_2"))
    assert "unallocated" in {f.check_id for f in found}
    assert "unallocated" not in {f.check_id for f in rulecheck.performance(box, submission())}


def test_thin_and_near_limit_results_are_flagged() -> None:
    request = {"secondary_limit_pct": "10", "secondary_operator": "<="}
    thin = Result("a", "s", 50.0, 3, 9.5, ())
    found = {f.check_id for f in rulecheck._risk(request, thin)}
    assert found == {"low_sample", "secondary_at_risk"}
    assert rulecheck._risk(request, Result("a", "s", 50.0, 40, 4.0, ())) == []


def test_a_dispute_is_logged_as_its_own_advice_finding() -> None:
    from form import FormLimit  # noqa: PLC0415

    task = full("case_52")
    ad, scope = next((r.ad, r.scope) for r in task.evidence.results(task.request))
    cap = FormLimit(
        kind="placement_cap",
        amount=1,
        ad_ids=[ad],
        scope_ids=[scope],
        source="question",
        quote="$1",
    )
    box = Toolbox(task, ConstraintForm(limits=[cap]))
    box.run(
        "plan_allocation", {"exclude": [], "disputed": [{"stated_limit": 0, "reason": "a price"}]}
    )
    found = rulecheck.disputes_logged(box, submission())
    assert [(f.severity, f.check_id) for f in found] == [("advice", "dispute_logged")]
