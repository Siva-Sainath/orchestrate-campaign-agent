from pathlib import Path

from baseline import solve, write
from bench import score_all, total
from data import DATASET, read_csv
from evidence import Evidence


def test_the_baseline_plans_every_sample_without_breaking_a_rule(tmp_path: Path) -> None:
    out = tmp_path / "plans.csv"
    write(solve(DATASET / "sample_marketing_requests.csv", Evidence()), out)
    marks = score_all(read_csv(out))
    assert min(total(m) for m in marks.values()) > 0


def test_a_missing_plan_scores_zero() -> None:
    assert sum(total(m) for m in score_all({}).values()) == 0
