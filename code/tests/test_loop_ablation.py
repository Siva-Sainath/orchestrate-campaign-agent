"""loop_ablation tells a repaired finding from a deleted item and from one the agent ignored."""

import json
from pathlib import Path

import loop_ablation


def finding(check: str, location: str) -> dict[str, str]:
    return {"check_id": check, "severity": "performance", "location": location}


def test_fixed_deleted_and_ignored_are_told_apart(tmp_path: Path) -> None:
    first = [
        finding("citation", "ad_1"),
        finding("citation", "ad_2"),
        finding("request_ask", "plan"),
    ]
    second = [finding("request_ask", "plan")]

    def submit(recs: list[dict[str, str]]) -> dict[str, str]:
        args = json.dumps({"creative_recommendations": recs, "comparisons": []})
        return {"stage": "tool", "tool": "submit_plan", "case": "c", "args": args}

    lines = [
        submit([{"ad_variant_id": "ad_1"}, {"ad_variant_id": "ad_2"}]),
        {"stage": "review", "case": "c", "turn": 0, "findings": first},
        submit([{"ad_variant_id": "ad_1"}]),
        {"stage": "review", "case": "c", "turn": 1, "findings": second},
    ]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(x) for x in lines))
    counts = loop_ablation.classify(*loop_ablation.load(path))
    assert counts["citation", "performance", "fixed"] == 1  # ad_1 repaired
    assert counts["citation", "performance", "deleted"] == 1  # ad_2 removed from the plan
    assert counts["request_ask", "performance", "ignored"] == 1
