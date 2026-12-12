import verify_rules


def test_rules_match_the_spec_and_breaks_are_caught() -> None:
    assert verify_rules.main() == 0
