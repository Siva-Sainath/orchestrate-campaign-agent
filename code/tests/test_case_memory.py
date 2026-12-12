import json
from pathlib import Path
from typing import Any

from case_memory import CaseMemory, lessons_for


class _FlatMeter:
    def embed(self, client: Any, model: str, texts: list[str]) -> list[list[float]]:
        return [[1.0] for _ in texts]


def _entry(case_id: str, campaign: str) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "campaign_id": campaign,
        "objective": "o",
        "operator": "<=",
        "kinds": [],
        "question": "where should the budget go",
        "vector": [1.0],
    }


def _request(case_id: str, campaign: str) -> dict[str, str]:
    return {
        "case_id": case_id,
        "campaign_id": campaign,
        "objective": "o",
        "secondary_operator": "<=",
        "question": "where should the budget go",
    }


def test_a_case_never_retrieves_itself_or_its_campaign_when_asked() -> None:
    entries = [_entry("a", "one"), _entry("b", "one"), _entry("c", "two")]
    memory = CaseMemory(entries, {}, None, _FlatMeter())  # type: ignore[arg-type]
    loo = memory.similar(_request("a", "one"))
    loco = memory.similar(_request("a", "one"), other_campaigns_only=True)
    assert {e["case_id"] for e in loo} == {"b", "c"}
    assert {e["case_id"] for e in loco} == {"c"}


def test_a_lesson_never_returns_to_the_case_that_taught_it(tmp_path: Path) -> None:
    path = tmp_path / "lessons.jsonl"
    row = {"trigger": "budget", "lesson": "x", "from_cases": ["a"], "from_campaigns": ["one"]}
    path.write_text(json.dumps(row))
    assert lessons_for(_request("a", "one"), path) == []
    assert lessons_for(_request("b", "one"), path) == ["x"]
    assert lessons_for(_request("b", "one"), path, other_campaigns_only=True) == []
