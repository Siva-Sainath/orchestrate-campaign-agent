"""The grader must not mark a projection at a booking price against historical totals."""

from types import SimpleNamespace
from typing import Any

from layers import l2_verifiable as l2


def marks(*, projected: bool) -> float:
    task: Any = SimpleNamespace(request={"secondary_limit_pct": "10", "secondary_operator": "<="})
    result: Any = SimpleNamespace(outcomes=90, secondary=7.6)
    said = {
        "primary": {"value": 45, "status": "projected"},
        "secondary": {"value": 7.6, "meets_limit": True},
        "want": 216.25,
        "projected": projected,
    }
    return l2._metric_marks(task, result, said)


def test_a_projected_block_value_is_not_counted_as_wrong() -> None:
    assert marks(projected=True) == 1.0


def test_a_wrong_value_elsewhere_still_counts() -> None:
    assert marks(projected=False) == 0.75
