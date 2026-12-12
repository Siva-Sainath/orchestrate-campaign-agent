import pytest
from data import DATASET, read_csv
from score import ALREADY_SEEN, HELD_BACK, compare, diagnose, held_out, wilson

SAMPLES = read_csv(DATASET / "sample_output.csv")


def test_held_out_set_is_fixed_and_unseen() -> None:
    hidden = held_out(SAMPLES)
    assert hidden == held_out(SAMPLES)
    assert len(hidden) == HELD_BACK
    assert not hidden & ALREADY_SEEN


def test_both_sides_of_the_split_have_ab_cases() -> None:
    hidden = held_out(SAMPLES)
    with_ab = {c for c, row in SAMPLES.items() if row["comparisons_json"] != "[]"}
    assert with_ab & hidden
    assert with_ab - hidden


def test_a_sample_plan_matches_itself() -> None:
    row = SAMPLES["case_01"]
    assert all(compare(row, row).values())


def test_changed_leftover_is_detected() -> None:
    row = SAMPLES["case_01"]
    changed = {**row, "unallocated_budget_usd": "999"}
    assert not compare(changed, row)["same_unallocated"]


def test_wilson_range_is_wide_for_few_cases() -> None:
    low, high = wilson(12, 12)
    assert low < 0.8
    assert high == pytest.approx(1.0)


def test_wilson_range_without_cases() -> None:
    assert wilson(0, 0) == (0.0, 1.0)


@pytest.mark.parametrize(
    ("dev", "held", "verdict"),
    [
        ((5, 25), (2, 12), "UNDERFIT"),
        ((24, 25), (6, 12), "OVERFIT"),
        ((22, 25), (10, 12), "no sign"),
    ],
)
def test_diagnose(dev: tuple[int, int], held: tuple[int, int], verdict: str) -> None:
    assert diagnose(dev, held).startswith(verdict)
