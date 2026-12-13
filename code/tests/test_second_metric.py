"""A pair whose second metric is pending, missing or failing is never funded (F10, writer gate)."""

import json

import pytest
from allot import why_not
from data import DATASET, load_cases, read_csv
from evidence import Evidence
from form import ConstraintForm
from task import Task
from verify import meets, verify_row

REQUESTS = DATASET / "marketing_requests.csv"
EVIDENCE = Evidence()


def unproven_pair() -> tuple[Task, str, str]:
    cases = load_cases(REQUESTS)
    requests = read_csv(REQUESTS)
    for case_id, request in requests.items():
        task = Task(cases[case_id], request, EVIDENCE)
        for r in task.evidence.results(request):
            if not meets(request, r.secondary):
                return task, r.ad, r.scope
    pytest.fail("no unproven pair in the data")


def test_the_allocator_gives_a_reason_for_every_unproven_pair() -> None:
    task, ad, scope = unproven_pair()
    result = next(r for r in task.evidence.results(task.request) if (r.ad, r.scope) == (ad, scope))
    assert why_not(task, ConstraintForm(limits=[]), result) is not None


def test_the_writer_refuses_a_row_that_funds_an_unproven_pair() -> None:
    task, ad, scope = unproven_pair()
    budget = int(float(task.request["budget_usd"]))
    row = {
        "case_id": task.request["case_id"],
        "allocations_json": json.dumps(
            [{"ad_variant_id": ad, "scope": {"scope_id": scope}, "allocation_usd": budget}]
        ),
        "unallocated_budget_usd": "0",
        "decision_metrics_json": "[]",
        "creative_recommendations_json": "[]",
        "comparisons_json": "[]",
        "evidence_refs_json": "[]",
        "rationale": "x",
    }
    problems = verify_row(task, ConstraintForm(limits=[]), row)
    assert any("not proven to pass the second limit" in p for p in problems)
