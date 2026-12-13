"""Golden sets: 30 note-selection cases and 15 citation cases, from the spec and the data."""

import json
from pathlib import Path
from typing import Any

import pytest
import rulecheck
from data import DATASET, read_csv
from evidence import Evidence, case_file, newest_notes
from form import ConstraintForm
from models import Submission
from test_fixes import full
from tools import Toolbox

GOLD = Path(__file__).parent / "golden"
NOTES = json.loads((GOLD / "notes.json").read_text())["cases"]
CITES = json.loads((GOLD / "citations.json").read_text())["cases"]
REQUESTS = read_csv(DATASET / "marketing_requests.csv")
EVIDENCE = Evidence()


def test_there_are_30_note_cases_and_15_citation_cases() -> None:
    assert (len(NOTES), len(CITES)) == (30, 15)


@pytest.mark.parametrize("case", NOTES, ids=lambda c: c.get("case_id") or c["name"])
def test_the_newest_note_in_effect_is_the_one_the_reader_sees(case: dict[str, Any]) -> None:
    if case["kind"] == "real":
        records = case_file(REQUESTS[case["case_id"]], EVIDENCE)
        got = {f"{x['ad_id']}@{x['scope_id']}": x["limit_id"] for x in records["ad_limits_newest"]}
        assert got == case["expected_newest"]
        return
    found = [x["limit_id"] for x in newest_notes(case["rows"], case["as_of"])]
    assert found == ([case["expected_newest"]] if case["expected_newest"] else [])


@pytest.mark.parametrize("case", CITES, ids=lambda c: c["name"])
def test_a_creative_claim_is_cited_from_the_cache_or_flagged(
    case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    box = Toolbox(full("case_236"), ConstraintForm(limits=[]))
    ad = box.records["ads"][0]
    box.records["video_segments"] = [{"segment_report_id": s} for s in case.get("segments", [])]
    monkeypatch.setattr(rulecheck, "_duration", lambda _ad: case["video_seconds"])
    monkeypatch.setattr(rulecheck, "_cache_text", lambda _ad: case.get("cache", "").lower())
    rec = {
        "ad_variant_id": ad["ad_id"],
        "element": "opening",
        "proposed_change": "x",
        "reference": case["reference"],
        "source_id": None,
    }
    plan = Submission.model_validate(
        {
            "allocation_id": "alloc_1",
            "creative_recommendations": [rec],
            "comparisons": [],
            "evidence": [],
            "rationale": "x" * 50,
            "responses": [],
        }
    )
    got = [f.severity for f in rulecheck.citations(box, plan)]
    assert got == ([] if case["expect"] == "ok" else [case["expect"]])
