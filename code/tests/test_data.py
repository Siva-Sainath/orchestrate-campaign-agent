from data import DATASET, cents, load_cases, parse_plan, read_csv
from rules import Limit, check, current_limit

CASES = load_cases(DATASET / "sample_marketing_requests.csv")
PLANS = read_csv(DATASET / "sample_output.csv")


def test_money_is_held_in_cents() -> None:
    assert cents("180.0") == 18000
    assert cents(0.55) == 55


def test_every_sample_request_is_loaded() -> None:
    assert set(CASES) == set(PLANS)


def test_case_reads_budget_and_scopes() -> None:
    case = CASES["case_01"]
    assert case.budget_cents == 18000
    assert case.scopes["scope_110"].eligible


def test_sample_plans_break_no_rule() -> None:
    broken = {c: check(CASES[c], parse_plan(row)) for c, row in PLANS.items()}
    assert not {c: found for c, found in broken.items() if found}


def test_a_cap_that_has_not_started_is_ignored() -> None:
    now = Limit(9000, None, "2026-01-01", "2026-01-01")
    later = Limit(100, None, "2026-01-02", "2026-02-01")
    assert current_limit((now, later), "2026-01-03") == now


def test_the_stricter_of_two_same_day_limits_wins() -> None:
    loose = Limit(9000, None, "2026-01-01", "2026-01-01")
    strict = Limit(5000, None, "2026-01-01", "2026-01-01")
    assert current_limit((loose, strict), "2026-01-01") == strict
