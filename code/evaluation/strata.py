"""The hard patterns in the data. Every test is on a data field, never on wording.

Evidence tool for the interview and the project report: not used to produce output.csv.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any

from evidence import Evidence, case_file


def _relevant(records: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    request = records["request"]
    rows = [
        (r["delivery_id"], r["event"], r)
        for r in records["outcome_reports"]
        if r["event"] == request["success_event"]
    ]
    return rows + [
        (r["delivery_id"], r["metric"], r)
        for r in records["secondary_reports"]
        if r["metric"] == request["secondary_metric"]
    ]


def limit_not_yet_in_effect(records: dict[str, Any], evidence: Evidence) -> bool:
    as_of = records["request"]["as_of"]
    scopes = {s["scope_id"] for s in records["scopes"]}
    return any(
        x["scope_id"] in scopes and x["reported_on"] <= as_of < x["effective_on"]
        for x in evidence.limits
    )


def pending_count(records: dict[str, Any], _: Evidence) -> bool:
    as_of = records["request"]["as_of"]
    return any((r["settles_on"] or "") > as_of for _d, _e, r in _relevant(records))


def blank_placement_cap(records: dict[str, Any], _: Evidence) -> bool:
    return any(s["eligible"] == 1 and s["max_spend_usd"] is None for s in records["scopes"])


def rate_at_limit(records: dict[str, Any], _: Evidence) -> bool:
    limit = float(records["request"]["secondary_limit_pct"])
    return any(r["secondary"] == limit for r in records["results"])


def snapshot_replaced(records: dict[str, Any], _: Evidence) -> bool:
    seen = Counter((delivery, name) for delivery, name, _row in _relevant(records))
    return any(n > 1 for n in seen.values())


def ab_rows(records: dict[str, Any], _: Evidence) -> bool:
    return bool(records["ab_tests"])


def video_segments(records: dict[str, Any], _: Evidence) -> bool:
    return bool(records["video_segments"])


def net_value(records: dict[str, Any], _: Evidence) -> bool:
    return bool(records["request"]["objective"] == "net_value")


STRATA: dict[str, Callable[[dict[str, Any], Evidence], bool]] = {
    "limit_not_yet_in_effect": limit_not_yet_in_effect,
    "pending_count": pending_count,
    "blank_placement_cap": blank_placement_cap,
    "rate_at_limit": rate_at_limit,
    "snapshot_replaced": snapshot_replaced,
    "ab_rows": ab_rows,
    "video_segments": video_segments,
    "net_value": net_value,
}


def membership(requests: dict[str, dict[str, str]], evidence: Evidence) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {name: [] for name in STRATA}
    for case_id, request in requests.items():
        records = case_file(request, evidence)
        for name, holds in STRATA.items():
            if holds(records, evidence):
                found[name].append(case_id)
    return found
