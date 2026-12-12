"""What every design is told about the data must be true of the data."""

from data import table
from prompts import PLAN_RULES


def test_settles_on_is_filled_exactly_when_a_report_has_no_value() -> None:
    for name, value in (("outcome_reports", "count"), ("secondary_reports", "numerator")):
        for row in table(name):
            assert (row[value] is None) == (row["settles_on"] is not None), row["report_id"]


def test_the_rules_say_how_to_read_it() -> None:
    assert "empty settles_on" in PLAN_RULES
