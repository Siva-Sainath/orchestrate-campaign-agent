"""Findings tell the agent exactly what to do, and clear when it did it (weak spots from run 3)."""

import rulecheck
from evidence import Result
from form import ConstraintForm
from test_fixes import full, submission
from tools import Toolbox

REQUEST = {"secondary_limit_pct": "10", "secondary_operator": "<="}


def test_a_near_limit_pair_clears_only_when_the_rationale_states_the_margin() -> None:
    near = Result("a", "s", 50.0, 40, 9.2, ())
    silent = rulecheck._risk(REQUEST, near, "Fund ad a.")
    assert [f.check_id for f in silent] == ["secondary_at_risk"]
    assert "margin" in silent[0].fix
    assert (
        rulecheck._risk(REQUEST, near, "Fund ad a; its 9.2% leaves 0.8 points to the limit.") == []
    )


def test_an_unanswered_ask_names_the_field_it_belongs_in() -> None:
    box = Toolbox(full("case_52"), ConstraintForm(limits=[]))
    box.form.asks = ["test_proposal", "peer_idea", "forecast"]
    found = rulecheck.asks(box, submission())
    fixes = {f.value: f.fix for f in found}
    assert "comparisons entry with status proposed" in fixes["test_proposal"]
    assert "read_peer" in fixes["peer_idea"]
    assert "project_outcomes" in fixes["forecast"]


def test_a_peer_ad_cited_in_evidence_answers_the_peer_ask() -> None:
    box = Toolbox(full("case_52"), ConstraintForm(limits=[]))
    box.form.asks = ["peer_idea"]
    box.records["peer_ads"] = [{"ad_id": "ad_91"}]
    cited = submission(evidence=[{"source_id": "ad_91", "detail": "peer"}])
    assert rulecheck.asks(box, cited) == []
    assert [f.value for f in rulecheck.asks(box, submission())] == ["peer_idea"]


def test_a_video_ad_whose_recommendation_cites_no_segment_gets_a_finding_with_the_weakest() -> None:
    box = Toolbox(full("case_52"), ConstraintForm(limits=[]))
    ad = box.records["ads"][0]["ad_id"]
    box.records["deliveries"] = [{"delivery_id": "d1", "ad_id": ad}]
    box.records["video_segments"] = [
        {"segment_report_id": "video-segment_1", "delivery_id": "d1", "segment_start_ms": 0,
         "segment_end_ms": 3000, "playbacks_at_start": 100, "playbacks_at_end": 40},
        {"segment_report_id": "video-segment_2", "delivery_id": "d1", "segment_start_ms": 3000,
         "segment_end_ms": 6000, "playbacks_at_start": 40, "playbacks_at_end": 38},
    ]  # fmt: skip
    rec = {"ad_variant_id": ad, "element": "opening", "proposed_change": "shorten",
           "reference": "the first scene", "source_id": None}  # fmt: skip
    found = [
        f
        for f in rulecheck.citations(box, submission(creative_recommendations=[rec]))
        if f.check_id == "segment_data"
    ]
    assert len(found) == 1
    assert "video-segment_1" in found[0].observed
    cited = {**rec, "reference": "video-segment_1"}
    assert not [
        f
        for f in rulecheck.citations(box, submission(creative_recommendations=[cited]))
        if f.check_id == "segment_data"
    ]
    worded = {**rec, "reference": "0-3s, see video-segment_1: retention 40%"}
    assert not [
        f for f in rulecheck.citations(box, submission(creative_recommendations=[worded]))
        if f.check_id == "segment_data"
    ]  # fmt: skip
    stamped = {**rec, "reference": "00:01-00:02"}
    assert not [
        f
        for f in rulecheck.citations(box, submission(creative_recommendations=[stamped]))
        if f.check_id == "segment_data"
    ]
