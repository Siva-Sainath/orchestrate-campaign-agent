"""One as_of gate for every read: nothing published, effective or settled after the cutoff."""

import datetime
from pathlib import Path

import pytest
from data import DATASET, read_csv
from evidence import Evidence, case_file
from planted import copy_dataset, insert

REQUESTS = read_csv(DATASET / "marketing_requests.csv")
SAMPLES = read_csv(DATASET / "sample_marketing_requests.csv")
ABSURD = 9_999_999


def day(text: str, shift: int) -> str:
    moved = datetime.date.fromisoformat(text) + datetime.timedelta(days=shift)
    return moved.isoformat()


def test_nothing_in_any_case_file_is_dated_after_the_cutoff() -> None:
    evidence = Evidence()
    for request in REQUESTS.values():
        as_of = request["as_of"]
        records = case_file(request, evidence)
        assert all(r["delivery_date"] <= as_of for r in records["deliveries"])
        for section in ("outcome_reports", "secondary_reports", "ab_tests", "video_segments"):
            assert all(r["reported_on"] <= as_of for r in records[section]), section
        for limit in records["ad_limits"]:
            assert limit["reported_on"] <= as_of
            assert limit["effective_on"] <= as_of, f"{limit['limit_id']} not yet in effect"
        for section in ("outcome_reports", "secondary_reports"):
            for report in records[section]:
                if (report["settles_on"] or "") > as_of:
                    assert report.get("count") is None, report["report_id"]
                    assert report.get("numerator") is None, report["report_id"]


def first_case(tmp_path: Path) -> tuple[Path, dict[str, str], dict[str, object]]:
    root = copy_dataset(tmp_path)
    request = SAMPLES["case_01"]
    record = case_file(request, Evidence(DATASET))
    return root, request, record


def planted_future_rows(root: Path, request: dict[str, str], record: dict[str, object]) -> None:
    after = day(request["as_of"], 1)
    delivery = record["deliveries"][0]  # type: ignore[index]
    scope, ad = delivery["scope_id"], delivery["ad_id"]
    insert(
        root,
        "ad_limits",
        limit_id="plant_a",
        scope_id=scope,
        ad_id=ad,
        max_spend_usd=ABSURD,
        remaining_capacity=ABSURD,
        effective_on=after,
        reported_on=day(after, -3),
        reason="planted: effective tomorrow",
    )
    insert(
        root,
        "outcome_reports",
        report_id="plant_b",
        delivery_id=delivery["delivery_id"],
        event=request["success_event"],
        stage="outcome",
        count=ABSURD,
        reported_on=after,
    )
    insert(
        root,
        "secondary_reports",
        report_id="plant_c",
        delivery_id=delivery["delivery_id"],
        metric=request["secondary_metric"],
        numerator=0,
        denominator=ABSURD,
        window_days=7,
        reported_on=after,
    )
    insert(
        root,
        "delivery_report",
        delivery_id="plant_d",
        scope_id=scope,
        delivery_date=after,
        impressions=ABSURD,
        clicks=ABSURD,
        spend_usd=ABSURD,
        ad_id=ad,
    )


def test_a_planted_future_row_changes_nothing(tmp_path: Path) -> None:
    root, request, record = first_case(tmp_path)
    planted_future_rows(root, request, record)
    after = case_file(request, Evidence(root), root)
    assert after == record
    assert Evidence(root).results(request) == Evidence(DATASET).results(request)


def test_a_limit_counts_from_its_effective_day_and_not_before(tmp_path: Path) -> None:
    root, request, record = first_case(tmp_path)
    delivery = record["deliveries"][0]  # type: ignore[index]
    insert(
        root,
        "ad_limits",
        limit_id="plant_e",
        scope_id=delivery["scope_id"],
        ad_id=delivery["ad_id"],
        max_spend_usd=1,
        remaining_capacity=None,
        effective_on=request["as_of"],
        reported_on=day(request["as_of"], -4),
        reason="planted: effective on the cutoff day",
    )
    ids = {x["limit_id"] for x in case_file(request, Evidence(root), root)["ad_limits"]}
    assert "plant_e" in ids
    earlier = {**request, "as_of": day(request["as_of"], -1)}
    ids = {x["limit_id"] for x in case_file(earlier, Evidence(root), root)["ad_limits"]}
    assert "plant_e" not in ids


@pytest.mark.parametrize("shift", [-1, 0, 1])
def test_a_report_counts_only_on_or_after_its_publication_day(tmp_path: Path, shift: int) -> None:
    root, request, record = first_case(tmp_path)
    delivery = record["deliveries"][0]  # type: ignore[index]
    insert(
        root,
        "outcome_reports",
        report_id="plant_f",
        delivery_id=delivery["delivery_id"],
        event=request["success_event"],
        stage="outcome",
        count=7,
        reported_on=day(request["as_of"], shift),
    )
    ids = {x["report_id"] for x in case_file(request, Evidence(root), root)["outcome_reports"]}
    assert ("plant_f" in ids) is (shift <= 0)


def test_a_newer_unsettled_report_makes_the_result_pending_not_the_older_number(
    tmp_path: Path,
) -> None:
    root = copy_dataset(tmp_path)
    request = SAMPLES["case_01"]
    settled = next(r for r in Evidence(DATASET).results(request) if r.outcomes)
    delivery = next(s for s in settled.sources if s.startswith("delivery_"))
    insert(
        root,
        "outcome_reports",
        report_id="plant_g",
        delivery_id=delivery,
        event=request["success_event"],
        stage="outcome",
        count=None,
        reported_on=request["as_of"],
        settles_on=day(request["as_of"], 2),
    )
    found = {(r.ad, r.scope): r for r in Evidence(root).results(request)}
    assert found[settled.ad, settled.scope].outcomes is None
