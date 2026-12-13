"""Facts and a verdict about one completed comparison, computed from the records (F6).

The verdict is code's: valid or invalid, with reasons. The plan may credit only a valid comparison.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import creative_fields

MIN_OUTCOMES_PER_ARM = (
    10  # picked by hand: fewer confirmed outcomes per arm is too thin to credit a test
)
LANGUAGES = {
    "en": "english",
    "hi": "hindi",
    "mr": "marathi",
    "te": "telugu",
    "ta": "tamil",
    "es": "spanish",
    "fr": "french",
    "de": "german",
    "ja": "japanese",
    "ko": "korean",
    "cy": "welsh",
    "vi": "vietnamese",
}
SPANISH_ALIASES = ("español", "espanol")


@dataclass(frozen=True)
class Verdict:
    valid: bool
    reasons: tuple[str, ...]


def arm_details(records: dict[str, Any], comparison_id: str) -> list[dict[str, Any]]:
    request = records["request"]
    runs = {d["delivery_id"]: d for d in records["deliveries"]}
    outcomes = {
        r["delivery_id"]: r
        for r in records["outcome_reports"]
        if r["event"] == request["success_event"]
    }
    seconds = {
        r["delivery_id"]: r
        for r in records["secondary_reports"]
        if r["metric"] == request["secondary_metric"]
    }
    detail = []
    for arm in (t for t in records["ab_tests"] if t["comparison_id"] == comparison_id):
        run = runs.get(arm["delivery_id"], {})
        outcome = outcomes.get(arm["delivery_id"], {})
        second = seconds.get(arm["delivery_id"], {})
        detail.append(
            {
                **arm,
                "ad_id": run.get("ad_id"),
                "scope_id": run.get("scope_id"),
                "delivery_date": run.get("delivery_date"),
                "spend_usd": run.get("spend_usd"),
                "confirmed_outcomes": outcome.get("count"),
                "outcome_report": outcome.get("report_id"),
                "second_numerator": second.get("numerator"),
                "second_denominator": second.get("denominator"),
                "second_report": second.get("report_id"),
            }
        )
    return detail


def _language_ok(audience: str | None, copy: str | None) -> bool:
    """Does the copy's language include the audience's language? Unknown either side: yes."""
    if not audience or not copy:
        return True
    wanted = LANGUAGES.get(audience.split("-")[0].lower())
    text = copy.lower()
    if wanted is None:
        return True
    if wanted == "spanish":
        return "spanish" in text or any(a in text for a in SPANISH_ALIASES) or text == "es"
    return wanted in text or text == audience.split("-")[0].lower()


def verdict(records: dict[str, Any], hidden_arms: int, comparison_id: str) -> Verdict:
    """valid unless: too few arms, an arm unpublished or pending, arms in different placements,
    audiences or days, copy language not the audience's, or too few confirmed outcomes."""
    detail = arm_details(records, comparison_id)
    reasons: list[str] = []
    if len(detail) < 2:  # noqa: PLR2004
        reasons.append("fewer than two arms are published by as_of")
    if hidden_arms:
        reasons.append(f"{hidden_arms} arm record(s) not published or not delivered by as_of")
    if any(d["confirmed_outcomes"] is None or d["second_numerator"] is None for d in detail):
        reasons.append("a result is pending")
    if len({d["scope_id"] for d in detail}) > 1:
        reasons.append("arms ran in different placements")
    scopes = {s["scope_id"]: s for s in records["scopes"]}
    if len({(scopes.get(d["scope_id"]) or {}).get("audience") for d in detail}) > 1:
        reasons.append("arms ran for different audiences")
    if len({d["delivery_date"] for d in detail}) > 1:
        reasons.append("arms ran on different days")
    for d in detail:
        fields = creative_fields.fields(d["ad_id"]) if d["ad_id"] else None
        audience = (scopes.get(d["scope_id"]) or {}).get("language")
        if fields and not _language_ok(audience, fields.language):
            reasons.append(
                f"{d['ad_id']} copy is {fields.language}, audience language is {audience}"
            )
    counts = [d["confirmed_outcomes"] for d in detail if d["confirmed_outcomes"] is not None]
    if counts and min(counts) < MIN_OUTCOMES_PER_ARM:
        reasons.append(
            f"an arm has {min(counts)} confirmed outcomes, fewer than {MIN_OUTCOMES_PER_ARM}"
        )
    return Verdict(not reasons, tuple(dict.fromkeys(reasons)))
