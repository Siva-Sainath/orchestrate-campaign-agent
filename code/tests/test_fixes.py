"""Block 2 fixes, one test each: data and code only, no model."""

import json
from types import SimpleNamespace
from typing import Any

import comparisons
import creative_fields
import evidence
import flags
import harness
import mediacheck
import metrics
import pytest
import rowmodel
import rulecheck
from data import DATASET, load_cases, read_csv
from evidence import Evidence, case_file, newest_notes, segment_stats
from form import ConstraintForm, FormLimit, PriceTerms
from models import CreativeFields, Submission
from task import Task
from tools import Toolbox

FULL = DATASET / "marketing_requests.csv"
EVIDENCE = Evidence()


def full(case_id: str) -> Task:
    return Task(load_cases(FULL)[case_id], read_csv(FULL)[case_id], EVIDENCE)


def limit(kind: str, source: str, **more: Any) -> FormLimit:
    base: dict[str, Any] = {
        "kind": kind,
        "amount": None,
        "ad_ids": [],
        "scope_ids": [],
        "source": source,
        "quote": "q",
    }
    return FormLimit.model_validate(base | more)


def submission(allocation: str = "alloc_1", **more: Any) -> Submission:
    base: dict[str, Any] = {
        "allocation_id": allocation,
        "creative_recommendations": [],
        "comparisons": [],
        "evidence": [],
        "rationale": "x" * 50,
        "responses": [],
    }
    return Submission.model_validate(base | more)


# F1 -------------------------------------------------------------------------------------------


def test_the_reader_gets_only_the_newest_note_per_ad_and_placement_case_236() -> None:
    task = full("case_236")
    records = case_file(task.request, task.evidence)
    newest = {(x["ad_id"], x["scope_id"]): x["limit_id"] for x in records["ad_limits_newest"]}
    assert newest == {
        ("ad_12", "scope_1179"): "ad-limit_629",
        ("ad_13", "scope_1179"): "ad-limit_626",
    }
    assert {x["limit_id"] for x in records["ad_limits"]} >= {"ad-limit_625", "ad-limit_628"}


def test_the_linked_sibling_note_is_in_the_reader_text() -> None:
    from form import source_texts  # noqa: PLC0415

    task = full("case_236")
    text = source_texts(case_file(task.request, task.evidence))["limit_note"]
    assert "Seattle mobile video clearance" in text
    assert "shared caption is enough" not in text  # superseded


def test_a_note_published_today_counts_and_one_effective_tomorrow_does_not() -> None:
    rows = [
        {"limit_id": "a", "scope_id": "s", "ad_id": "x", "max_spend_usd": 1.0,
         "remaining_capacity": None, "reported_on": "2026-01-01", "effective_on": "2026-01-01"},
        {"limit_id": "b", "scope_id": "s", "ad_id": "x", "max_spend_usd": 1.0,
         "remaining_capacity": None, "reported_on": "2026-01-05", "effective_on": "2026-01-05"},
        {"limit_id": "c", "scope_id": "s", "ad_id": "x", "max_spend_usd": 1.0,
         "remaining_capacity": None, "reported_on": "2026-01-04", "effective_on": "2026-01-06"},
    ]  # fmt: skip
    assert [x["limit_id"] for x in newest_notes(rows, "2026-01-05")] == ["b"]
    assert [x["limit_id"] for x in newest_notes(rows, "2026-01-04")] == ["a"]


def test_flag_off_restores_every_note(monkeypatch: pytest.MonkeyPatch) -> None:
    from form import source_texts  # noqa: PLC0415

    monkeypatch.setenv("FLAG_NEWEST_NOTES", "0")
    task = full("case_236")
    text = source_texts(case_file(task.request, task.evidence))["limit_note"]
    assert "shared caption is enough" in text


# F3 and F4 ------------------------------------------------------------------------------------


def test_a_note_exclusion_cannot_be_disputed_but_a_question_cap_can() -> None:
    task = full("case_52")
    ad, scope = next((r.ad, r.scope) for r in task.evidence.results(task.request))
    ban = limit("exclude", "limit_note", ad_ids=[ad], scope_ids=[scope])
    cap = limit("placement_cap", "question", amount=1, ad_ids=[ad], scope_ids=[scope])
    box = Toolbox(task, ConstraintForm(limits=[ban, cap]))
    refused = json.loads(
        box.run(
            "plan_allocation", {"exclude": [], "disputed": [{"stated_limit": 0, "reason": "x"}]}
        )
    )
    assert refused["code"] == "not_disputable"
    allowed = json.loads(
        box.run(
            "plan_allocation", {"exclude": [], "disputed": [{"stated_limit": 1, "reason": "x"}]}
        )
    )
    assert allowed["allocation_id"] == "alloc_1"


def test_the_flag_lets_the_old_dispute_through(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FLAG_NO_EXCLUSION_DISPUTES", "0")
    assert limit("must_show", "brief").disputable()
    monkeypatch.delenv("FLAG_NO_EXCLUSION_DISPUTES")
    assert not limit("must_show", "brief").disputable()
    assert limit("shared_cap", "brief", amount=5).disputable()


def test_a_check_judges_the_readers_form_minus_only_allowed_disputes() -> None:
    task = full("case_52")
    ad, scope = next((r.ad, r.scope) for r in task.evidence.results(task.request))
    ban = limit("exclude", "limit_note", ad_ids=[ad], scope_ids=[scope])
    cap = limit("placement_cap", "question", amount=1, ad_ids=[ad], scope_ids=[scope])
    box = Toolbox(task, ConstraintForm(limits=[ban, cap]))
    box.run("plan_allocation", {"exclude": [], "disputed": [{"stated_limit": 1, "reason": "x"}]})
    assert rulecheck.checked_form(box, "alloc_1").limits == [ban]
    box.allocations["alloc_1"].disputed.append(SimpleNamespace(stated_limit=0, reason="x"))  # type: ignore[arg-type]
    assert rulecheck.checked_form(box, "alloc_1").limits == [ban]  # the ban stays even if forced


# F2 -------------------------------------------------------------------------------------------


def _funded_box(case_id: str, *limits: FormLimit) -> tuple[Toolbox, str, str]:
    task = full(case_id)
    box = Toolbox(task, ConstraintForm(limits=list(limits)))
    box.run("plan_allocation", {"exclude": [], "disputed": []})
    line = box.allocations["alloc_1"].lines[0]
    return box, line.ad_id, line.scope_id


@pytest.mark.parametrize(
    ("kind", "answer", "severity"),
    [
        ("must_not_show", "yes", "performance"),
        ("must_not_show", "no", None),
        ("must_show", "no", "performance"),
        ("must_show", "yes", None),
        ("must_show", "unclear", "advice"),
        ("must_not_show", "error", "advice"),
    ],
)
def test_a_picture_break_must_be_answered_and_an_unclear_one_is_only_a_note(
    kind: str, answer: str, severity: str | None
) -> None:
    probe, ad, scope = _funded_box("case_52")
    rule = limit(
        kind, "limit_note", ad_ids=[ad], scope_ids=[scope], subject="another store address"
    )
    box, ad, scope = _funded_box("case_52", rule)
    box.media = lambda _ad, _ask: mediacheck.MediaVerdict(answer, "saw it")  # type: ignore[arg-type]
    found = rulecheck.show_rules(box, submission(), ConstraintForm(limits=[rule]))
    assert [f.severity for f in found] == ([severity] if severity else [])
    assert probe is not box


def test_a_text_only_ad_is_no_media_and_never_blocks() -> None:
    ad = {"ad_id": "ad_12", "media_path": ""}
    assert mediacheck.check(None, ad, mediacheck.Ask("q")).status == "no_media"
    ad = {"ad_id": "ad_x", "media_path": "media/does_not_exist.jpg"}
    assert mediacheck.check(None, ad, mediacheck.Ask("q")).status == "error"


def test_video_frames_are_centred_in_equal_slices_over_the_whole_video() -> None:
    times = mediacheck.frame_times(80.0, 8)
    assert times[0] == pytest.approx(5.0)
    assert times[-1] == pytest.approx(75.0)
    assert all(0 < t < 80 for t in times)


def test_the_cache_key_changes_with_the_file_the_model_and_the_question(tmp_path: Any) -> None:
    a, b = tmp_path / "a.jpg", tmp_path / "b.jpg"
    a.write_bytes(b"1")
    b.write_bytes(b"2")
    keys = {
        mediacheck.digest([a], "m", "q"),
        mediacheck.digest([b], "m", "q"),
        mediacheck.digest([a], "n", "q"),
        mediacheck.digest([a], "m", "r"),
    }
    assert len(keys) == 4


# F6 -------------------------------------------------------------------------------------------


def _records(**scope: Any) -> dict[str, Any]:
    arm = {"comparison_id": "c", "reported_on": "2026-01-01"}
    return {
        "request": {"success_event": "e", "secondary_metric": "m"},
        "ab_tests": [
            {**arm, "arm_id": "arm_01", "delivery_id": "d1"},
            {**arm, "arm_id": "arm_02", "delivery_id": "d2"},
        ],
        "deliveries": [
            {"delivery_id": "d1", "ad_id": "ad_1", "scope_id": "s1", "delivery_date": "2026-01-01"},
            {"delivery_id": "d2", "ad_id": "ad_2", "scope_id": "s1", "delivery_date": "2026-01-01"},
        ],
        "outcome_reports": [
            {"delivery_id": "d1", "event": "e", "count": 50, "report_id": "o1"},
            {"delivery_id": "d2", "event": "e", "count": 40, "report_id": "o2"},
        ],
        "secondary_reports": [
            {
                "delivery_id": "d1",
                "metric": "m",
                "numerator": 1,
                "denominator": 9,
                "report_id": "s1",
            },
            {
                "delivery_id": "d2",
                "metric": "m",
                "numerator": 2,
                "denominator": 9,
                "report_id": "s2",
            },
        ],
        "scopes": [{"scope_id": "s1", "audience": "a", "language": scope.get("language")}],
    }


def test_a_clean_comparison_is_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(creative_fields, "fields", lambda _ad: None)
    assert comparisons.verdict(_records(), 0, "c").valid


def test_each_invalid_reason_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(creative_fields, "fields", lambda _ad: None)
    pending = _records()
    pending["outcome_reports"][0]["count"] = None
    assert "a result is pending" in comparisons.verdict(pending, 0, "c").reasons
    assert any("not published" in r for r in comparisons.verdict(_records(), 1, "c").reasons)
    other = _records()
    other["deliveries"][1]["scope_id"] = "s2"
    assert "arms ran in different placements" in comparisons.verdict(other, 0, "c").reasons
    days = _records()
    days["deliveries"][1]["delivery_date"] = "2026-01-02"
    assert "arms ran on different days" in comparisons.verdict(days, 0, "c").reasons
    thin = _records()
    thin["outcome_reports"][1]["count"] = 3
    assert any("fewer than" in r for r in comparisons.verdict(thin, 0, "c").reasons)
    one = _records()
    one["ab_tests"].pop()
    assert not comparisons.verdict(one, 0, "c").valid


def test_copy_language_must_match_the_audience_language(monkeypatch: pytest.MonkeyPatch) -> None:
    def hindi_copy(_ad: str) -> CreativeFields:
        return CreativeFields(
            visible_text="", language="English", currencies=[], places=[], claims=[],
            copy_image_mismatch=None, embedded_instruction=None, unreadable=False,
        )  # fmt: skip

    monkeypatch.setattr(creative_fields, "fields", hindi_copy)
    found = comparisons.verdict(_records(language="hi-IN"), 0, "c")
    assert not found.valid
    assert any("audience language is hi-IN" in r for r in found.reasons)
    assert comparisons.verdict(_records(language="en-US"), 0, "c").valid
    assert comparisons.verdict(_records(language=None), 0, "c").valid


# F8 -------------------------------------------------------------------------------------------


def terms(**more: Any) -> PriceTerms:
    base: dict[str, Any] = {
        "quote": "q",
        "per_arm_usd": 25,
        "arms": None,
        "one_time_fees_usd": None,
        "delivery_days": None,
        "reporting_days": None,
        "use_by_date": "",
    }
    return PriceTerms.model_validate(base | more)


def test_test_cost_is_both_arms_plus_fees_and_fits_the_balance() -> None:
    got = rulecheck.test_fields([terms()], "2026-11-22", 60)  # the case_636 sample
    assert got == {
        "estimated_cost_usd": 50,
        "available_for_test_usd": 60,
        "fits_budget": True,
        "fits_deadline": None,
    }
    short = rulecheck.test_fields([terms(per_arm_usd=27, one_time_fees_usd=6)], "2026-11-22", 30)
    assert short["estimated_cost_usd"] == 60
    assert short["fits_budget"] is False


def test_an_unknown_price_gives_null_everywhere_never_false() -> None:
    got = rulecheck.test_fields([terms(per_arm_usd=None)], "2026-11-22", 60)
    assert got["estimated_cost_usd"] is None
    assert got["available_for_test_usd"] is None
    assert got["fits_budget"] is None
    assert rulecheck.test_fields([], "2026-11-22", 60)["fits_budget"] is None


def test_the_deadline_needs_a_stated_date_and_both_day_counts() -> None:
    ok = terms(use_by_date="2026-12-10", delivery_days=7, reporting_days=3)
    assert rulecheck.test_fields([ok], "2026-11-22", 100)["fits_deadline"] is True
    late = terms(use_by_date="2026-11-30", delivery_days=7, reporting_days=3)
    assert rulecheck.test_fields([late], "2026-11-22", 100)["fits_deadline"] is False
    assert (
        rulecheck.test_fields([terms(use_by_date="2026-12-10")], "2026-11-22", 9)["fits_deadline"]
        is None
    )
    assert rulecheck.test_fields([terms()], "2026-11-22", 100)["fits_deadline"] is None


# F7 and F13 -----------------------------------------------------------------------------------


def test_video_segments_are_computed_in_code_with_ids_and_bounds() -> None:
    rows = [
        {"segment_report_id": "vs_1", "delivery_id": "d", "segment_start_ms": 0,
         "segment_end_ms": 3000, "playbacks_at_start": 200, "playbacks_at_end": 150,
         "cta_clicks": 10, "reported_on": "2026-01-01"},
        {"segment_report_id": "vs_2", "delivery_id": "d", "segment_start_ms": 3000,
         "segment_end_ms": 6000, "playbacks_at_start": 0, "playbacks_at_end": 0,
         "cta_clicks": None, "reported_on": "2026-01-01"},
    ]  # fmt: skip
    first, second = segment_stats(rows)
    assert (first["retention"], first["cta_click_rate"]) == (0.75, 0.05)
    assert (first["window_start_s"], first["window_end_s"]) == (0, 3)
    assert second["retention"] is None
    assert second["cta_click_rate"] is None


def test_a_brief_line_dated_after_as_of_is_dropped(tmp_path: Any) -> None:
    (tmp_path / "x.md").write_text(
        "- **Campaign ID** `campaign_9`\nRevised budget 2026-12-20.\nOld.\n"
    )
    assert "Revised" not in evidence._brief(tmp_path, "campaign_9", "2026-12-10")
    assert "Revised" in evidence._brief(tmp_path, "campaign_9", "2026-12-20")


def _cited(box: Toolbox, reference: str | None, ad: str = "ad_12") -> list[Any]:
    rec = {
        "ad_variant_id": ad, "element": "opening", "proposed_change": "open on the phone",
        "reference": reference, "source_id": None,
    }  # fmt: skip
    return rulecheck.citations(box, submission(creative_recommendations=[rec]))


def test_a_creative_claim_must_cite_something_in_the_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    box = Toolbox(full("case_236"), ConstraintForm(limits=[]))
    assert [f.severity for f in _cited(box, None)] == ["performance"]
    assert [f.severity for f in _cited(box, "zebra quartz walrus unrelated")] == ["advice"]
    copy = box.records["ads"][0]["ad_copy"]
    assert _cited(box, copy.split(".")[0]) == []
    monkeypatch.setattr(rulecheck, "_duration", lambda _ad: 8.0)
    assert [f.severity for f in _cited(box, "00:30-00:35")] == ["hard"]
    assert _cited(box, "00:03-00:04") == []


def test_non_usd_copy_is_flagged_when_the_plan_is_silent(monkeypatch: pytest.MonkeyPatch) -> None:
    box, _, _ = _funded_box("case_236")
    fields = CreativeFields(
        visible_text="", language="English", currencies=["INR"], places=[], claims=[],
        copy_image_mismatch=None, embedded_instruction=None, unreadable=False,
    )  # fmt: skip
    monkeypatch.setattr(creative_fields, "fields", lambda _ad: fields)
    found = rulecheck.currency(box, submission())
    assert found
    assert found[0].check_id == "currency"
    monkeypatch.setattr(
        creative_fields,
        "fields",
        lambda _ad: fields.model_copy(update={"currencies": ["USD", "$"]}),
    )
    assert rulecheck.currency(box, submission()) == []


def test_a_claim_repeated_without_evidence_is_hard(monkeypatch: pytest.MonkeyPatch) -> None:
    fields = CreativeFields(
        visible_text="", language="English", currencies=[], places=[], claims=["Win a free car"],
        copy_image_mismatch=None, embedded_instruction=None, unreadable=False,
    )  # fmt: skip
    monkeypatch.setattr(creative_fields, "fields", lambda _ad: fields)
    rec = {
        "ad_variant_id": "ad_12",
        "element": "headline",
        "proposed_change": "Keep: win a free car!",
        "reference": None,
        "source_id": None,
    }
    plan = submission(creative_recommendations=[rec])
    assert [f.severity for f in rulecheck.claims(plan)] == ["hard"]
    backed = submission(
        creative_recommendations=[rec],
        evidence=[{"source_id": "ad_12", "detail": "terms say win a free car is a real prize"}],
    )
    assert rulecheck.claims(backed) == []


# L2 -------------------------------------------------------------------------------------------


def test_the_wilson_rule_flags_only_a_clear_gap() -> None:
    from evidence import Result  # noqa: PLC0415

    def r(outcomes: int, spend: float) -> Result:
        return Result("a", "s", spend, outcomes, None, ())

    assert rulecheck.clearly_worse(r(10, 100), r(40, 100))
    assert not rulecheck.clearly_worse(r(18, 100), r(22, 100))  # intervals overlap
    assert not rulecheck.clearly_worse(r(2, 100), r(8, 100))  # too little data
    assert not rulecheck.clearly_worse(r(40, 100), r(10, 100))


# F5 -------------------------------------------------------------------------------------------


def test_the_writer_refuses_a_row_that_is_not_the_typed_shape() -> None:
    row = {
        "allocations_json": '[{"ad_variant_id":"ad_1","scope":{"scope_id":"s"},'
        '"allocation_usd":1.5}]',
        "decision_metrics_json": "[]",
        "creative_recommendations_json": '[{"element":"x"}]',
        "comparisons_json": '[{"status":"proposed","comparison_id":null,"arms":[],"varied":[],'
        '"held_fixed":[],"fits_budget":false}]',
        "evidence_refs_json": "[]",
    }
    found = rowmodel.problems(row)
    assert len(found) == 3
    assert any("no cost" in f for f in found)


def test_every_flag_name_is_known_and_on_by_default_except_metric_rows() -> None:
    assert all(flags.on(n) for n in flags.NAMES if n != "metric_rows")
    assert not flags.on("metric_rows")
    with pytest.raises(KeyError):
        flags.on("nope")


def test_all_37_worked_samples_fit_the_row_model_and_nothing_else_does() -> None:
    import csv  # noqa: PLC0415

    text = (DATASET / "sample_output.csv").read_text(encoding="utf-8")
    rows = list(csv.DictReader(text.splitlines()))
    assert len(rows) == 37
    assert [p for r in rows for p in rowmodel.problems(r)] == []
    bad = {**rows[0], "decision_metrics_json": '[{"verdict":"pass"}]'}
    assert rowmodel.problems(bad)
    extra = json.loads(rows[0]["comparisons_json"] or "[]") or [{}]
    extra[0]["findings"] = []
    assert rowmodel.problems({**rows[0], "comparisons_json": json.dumps(extra)})
    wrong_enum = json.loads(rows[1]["decision_metrics_json"])
    wrong_enum[0]["secondary"]["meets_limit"] = "yes"
    assert rowmodel.problems({**rows[1], "decision_metrics_json": json.dumps(wrong_enum)})


def test_metric_rows_lists_every_result_by_default_like_the_samples(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import harness  # noqa: PLC0415

    box = Toolbox(full("case_52"), ConstraintForm(limits=[]))
    box.run("plan_allocation", {"exclude": [], "disputed": []})
    box.submitted = submission()
    rows = harness._metrics(box.task, box.form, box)
    assert len(rows) == len(box.task.evidence.results(box.task.request))
    monkeypatch.setenv("FLAG_METRIC_ROWS", "1")
    assert len(harness._metrics(box.task, box.form, box)) <= len(rows)


def test_the_conservative_step_does_not_drop_money_for_a_wrong_id_or_citation() -> None:
    assert "does not by itself take money" in harness.CONSERVATIVE
    assert "breaks a limit" in harness.CONSERVATIVE


def test_metric_rows_carry_the_spend_and_outcomes_behind_the_primary_value() -> None:
    task = full("case_236")
    rows = metrics.metric_rows(task, ConstraintForm(limits=[]))
    assert rows
    for row in rows:
        assert set(row) >= {"spend_usd", "qualifying_outcomes"}
        primary = row["primary"]
        if primary["status"] == "confirmed" and primary["name"] == "cost_per_outcome":
            assert round(row["spend_usd"] / row["qualifying_outcomes"], 2) == primary["value"]
