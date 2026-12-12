from bench import score_all, total


def test_a_missing_plan_scores_zero() -> None:
    assert sum(total(m) for m in score_all({}).values()) == 0
