from form import source_texts


def test_each_limit_note_says_which_ad_and_placement_it_belongs_to() -> None:
    records = {
        "request": {"question": "q"},
        "brief": "b",
        "ad_limits": [
            {"ad_id": "ad_1", "scope_id": "scope_9", "reason": "No appointments remain."},
            {"ad_id": "ad_2", "scope_id": "scope_9", "reason": "Cleared up to $50."},
        ],
    }
    notes = source_texts(records)["limit_note"].splitlines()
    assert notes == [
        "[ad_1 at scope_9] No appointments remain.",
        "[ad_2 at scope_9] Cleared up to $50.",
    ]
