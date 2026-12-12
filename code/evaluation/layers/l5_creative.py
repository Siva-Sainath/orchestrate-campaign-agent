"""L5: score a creative recommendation against a recorded A/B winner it was never shown."""

from __future__ import annotations

from typing import Any

from data import DATASET, read_csv, table
from evidence import Evidence
from verify import meets

Winners = dict[str, dict[str, Any]]


Rates = tuple[float, float]


def _rates(evidence: Evidence, delivery: str, request: dict[str, str]) -> Rates | None:
    """Cost per qualifying outcome and limit rate for one arm, from settled reports."""
    counts = [
        r
        for r in evidence.outcomes.get(delivery, [])
        if r["event"] == request["success_event"] and r["count"] is not None
    ]
    rates = [
        r
        for r in evidence.secondary.get(delivery, [])
        if r["metric"] == request["secondary_metric"] and r["numerator"] is not None
    ]
    if not counts or not rates:
        return None
    count = max(counts, key=lambda r: r["reported_on"])["count"]
    rate = max(rates, key=lambda r: r["reported_on"])
    spend = next(
        d["spend_usd"]
        for runs in evidence.deliveries.values()
        for d in runs
        if d["delivery_id"] == delivery
    )
    if not count or not rate["denominator"]:
        return None
    return spend / count, 100 * rate["numerator"] / rate["denominator"]


def recorded_winners(evidence: Evidence) -> Winners:
    """The cheapest arm that passes the limit, for tests whose arms all have settled reports."""
    requests = [
        *read_csv(DATASET / "marketing_requests.csv").values(),
        *read_csv(DATASET / "sample_marketing_requests.csv").values(),
    ]
    campaign_of = {r["ad_id"]: r["campaign_id"] for r in table("ads")}
    ad_of = {d["delivery_id"]: d["ad_id"] for runs in evidence.deliveries.values() for d in runs}
    arms: dict[str, dict[str, list[str]]] = {}
    for t in evidence.tests:
        arms.setdefault(t["comparison_id"], {}).setdefault(t["arm_id"], []).append(t["delivery_id"])
    found: Winners = {}
    for name, by_arm in arms.items():
        campaign = campaign_of[ad_of[next(iter(by_arm.values()))[0]]]
        request = next((r for r in requests if r["campaign_id"] == campaign), None)
        if request is None:
            continue
        measured = {arm: _rates(evidence, ids[0], request) for arm, ids in by_arm.items()}
        if any(v is None for v in measured.values()):
            continue
        passing = {a: v[0] for a, v in measured.items() if v and meets(request, v[1])}
        if passing:
            best = min(passing, key=lambda a: (passing[a], a))
            found[name] = {"winner": best, "arms": sorted(by_arm), "campaign": campaign}
    return found


def score(winners: Winners, predicted: dict[str, str]) -> dict[str, float]:
    hits = [predicted.get(name) == w["winner"] for name, w in winners.items()]
    chance = sum(1 / len(w["arms"]) for w in winners.values()) / len(winners)
    return {"score": sum(hits) / len(hits), "chance": chance, "n": float(len(hits))}
