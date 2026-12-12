"""The decisions a model may make. Money is always worked out from these by code."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

Pair = tuple[str, str]


def _object(**properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _array(items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


TEXT = {"type": "string"}
MAYBE_TEXT = {"type": ["string", "null"]}
NUMBER = {"type": "number"}
PAIR = _object(ad_id=TEXT, scope_id=TEXT)

MONEY = {
    "exclude": _array(PAIR),
    "value_per_outcome": _array(_object(ad_id=TEXT, usd=NUMBER)),
    "whole_bookings": _array(_object(ad_id=TEXT, scope_id=TEXT, usd=NUMBER)),
    "max_bookings": {"type": ["integer", "null"]},
}
ADVICE = {
    "comparisons": _array(
        _object(
            status={"type": "string", "enum": ["analyzed", "proposed"]},
            comparison_id=MAYBE_TEXT,
            arms=_array(TEXT),
            varied=_array(TEXT),
            held_fixed=_array(TEXT),
            finding=MAYBE_TEXT,
            decision_rule=MAYBE_TEXT,
        )
    ),
    "creative_recommendations": _array(
        _object(
            ad_variant_id=MAYBE_TEXT,
            element=TEXT,
            proposed_change=TEXT,
            reference=MAYBE_TEXT,
            source_id=MAYBE_TEXT,
        )
    ),
    "evidence": _array(_object(source_id=TEXT, detail=TEXT)),
    "rationale": TEXT,
}
MONEY_SCHEMA = _object(**MONEY)
ADVICE_SCHEMA = _object(**ADVICE)
FULL_SCHEMA = _object(**MONEY, **ADVICE)


@dataclass(frozen=True)
class Directives:
    exclude: frozenset[Pair] = frozenset()
    value_per_outcome: dict[str, float] = field(default_factory=dict)
    whole_bookings: dict[Pair, int] = field(default_factory=dict)
    max_bookings: int | None = None
    comparisons: tuple[dict[str, Any], ...] = ()
    creative: tuple[dict[str, Any], ...] = ()
    evidence: tuple[dict[str, str], ...] = ()
    rationale: str = ""

    @classmethod
    def parse(cls, raw: dict[str, Any], question: str) -> Directives:
        """Money figures are only accepted if the client actually wrote them."""
        stated = {n for n in _numbers(question)}
        return cls(
            exclude=frozenset((x["ad_id"], x["scope_id"]) for x in raw.get("exclude", [])),
            value_per_outcome={
                x["ad_id"]: float(x["usd"])
                for x in raw.get("value_per_outcome", [])
                if float(x["usd"]) in stated
            },
            whole_bookings={
                (x["ad_id"], x["scope_id"]): round(float(x["usd"]) * 100)
                for x in raw.get("whole_bookings", [])
                if float(x["usd"]) in stated and float(x["usd"]) > 0
            },
            max_bookings=raw.get("max_bookings"),
            comparisons=tuple(raw.get("comparisons", [])),
            creative=tuple(raw.get("creative_recommendations", [])),
            evidence=tuple(raw.get("evidence", [])),
            rationale=str(raw.get("rationale", "")),
        )


def _numbers(text: str) -> list[float]:
    cleaned = "".join(c if c.isdigit() or c == "." else " " for c in text.replace(",", ""))
    return [
        float(t.strip(".")) for t in cleaned.split() if t.strip(".").replace(".", "", 1).isdigit()
    ]
