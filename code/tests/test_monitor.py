import monitor


def summary(t: float, s: float, **seen: float) -> dict[str, float | None]:
    empty: dict[str, float | None] = dict.fromkeys(("H_l1", "T_l3", "S_l3", "M_pass"))
    return {**empty, "T_l1": t, "T_l2": t, "S_l2": s, **seen}


def test_gaps_are_reported_only_when_both_sides_exist() -> None:
    assert monitor.gaps(summary(0.9, 0.7)) == {"T_minus_S_l2": 0.2}
    assert monitor.gaps(summary(0.9, 0.7, H_l1=0.8))["T_minus_H_l1"] == 0.1


def test_tuning_up_while_stress_or_relations_fall_is_flagged() -> None:
    before = summary(0.8, 0.7, M_pass=0.9)
    assert monitor.overfit(before, summary(0.9, 0.6, M_pass=0.9))
    assert monitor.overfit(before, summary(0.9, 0.7, M_pass=0.5))


def test_both_rising_is_not_overfit_and_neither_is_a_first_run() -> None:
    before = summary(0.8, 0.7, M_pass=0.8)
    assert not monitor.overfit(before, summary(0.9, 0.75, M_pass=0.9))
    assert not monitor.overfit(None, summary(0.9, 0.6))
