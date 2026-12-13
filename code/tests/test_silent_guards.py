"""The two hard checks that never fired in run 3 (audit D): each must fire on a planted fault
and stay quiet on the clean plan. No model call."""

from typing import Any

import checks
from form import ConstraintForm
from test_fixes import _funded_box


def _raw(box: Any, amount: float, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """A raw plan with one line; whatever the line does not take is left unallocated."""
    line = box.allocations["alloc_1"].lines[0]
    left = float(box.task.request["budget_usd"]) - amount
    return {
        "allocations": [
            {
                "ad_variant_id": line.ad_id,
                "scope": {"scope_id": line.scope_id},
                "allocation_usd": amount,
                **(extra or {}),
            }
        ],
        "unallocated_budget_usd": left,
        "decision_metrics": [],
        "comparisons": [],
        "creative_recommendations": [],
        "evidence": [],
        "rationale": "Fund the eligible placement within the limits.",
    }


def test_within_limits_fires_on_a_plan_over_budget_and_on_cents() -> None:
    box, _, _ = _funded_box("case_52")
    budget = float(box.task.request["budget_usd"])
    form = ConstraintForm(limits=[])
    line = box.allocations["alloc_1"].lines[0]
    clean = _raw(box, line.allocation_usd)
    assert checks.within_limits(box.task, form, clean) == []
    over = _raw(box, budget + 50)
    assert {f.check_id for f in checks.within_limits(box.task, form, over)} == {"within_limits"}
    cents = _raw(box, line.allocation_usd - 0.5)
    assert any("whole dollars" in f.observed for f in checks.within_limits(box.task, form, cents))


def test_writer_row_fires_on_a_key_the_samples_do_not_use() -> None:
    box, _, _ = _funded_box("case_52")
    line = box.allocations["alloc_1"].lines[0]
    clean = _raw(box, line.allocation_usd)
    assert checks.writer_row(box, clean) == []
    extra = _raw(box, line.allocation_usd, extra={"note": "x"})
    found = checks.writer_row(box, extra)
    assert found
    assert {f.check_id for f in found} == {"writer_row"}
    assert {f.severity for f in found} == {"hard"}
