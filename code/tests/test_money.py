"""Money is written as the samples write it, and a fraction of a dollar is sent back."""

import json
from typing import Any

from data import DATASET, load_cases, read_csv
from evidence import Evidence
from form import ConstraintForm
from plan import to_row
from task import Task
from verify import verify

REQUESTS = DATASET / "sample_marketing_requests.csv"


def plan(spend: float, left: float) -> dict[str, Any]:
    keys = ("decision_metrics", "creative_recommendations", "comparisons", "evidence")
    bought = [{"ad_variant_id": "a", "scope": {"scope_id": "s"}, "allocation_usd": spend}]
    return {
        **{k: [] for k in keys},
        "allocations": bought,
        "unallocated_budget_usd": left,
        "rationale": "",
    }


def test_whole_amounts_are_written_without_a_decimal_point() -> None:
    row = to_row("case_01", plan(135.0, 45.0))
    assert row["unallocated_budget_usd"] == "45"
    assert json.dumps(json.loads(row["allocations_json"])[0]["allocation_usd"]) == "135"


def test_a_fraction_of_a_dollar_is_a_violation() -> None:
    task = Task(load_cases(REQUESTS)["case_01"], read_csv(REQUESTS)["case_01"], Evidence())
    found = verify(task, ConstraintForm(limits=[]), plan(10.5, 169.5))
    assert any("whole dollars" in problem for problem in found)
