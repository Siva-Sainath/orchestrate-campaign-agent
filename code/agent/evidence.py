"""Turn the database into per-ad, per-placement results visible on the decision date."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from data import DATASET, table

Row = dict[str, Any]


@dataclass(frozen=True)
class Result:
    ad: str
    scope: str
    spend: float
    outcomes: int | None
    secondary: float | None
    sources: tuple[str, ...]
    projected: bool = False


VALUES = ("count", "numerator")


def gated(row: Row, as_of: str) -> Row:
    """A report that has not settled by the cutoff carries no value: it is pending."""
    if (row.get("settles_on") or "") > as_of:
        return {**row, **dict.fromkeys(VALUES, None)} if any(k in row for k in VALUES) else row
    return row


def _latest(rows: list[Row], as_of: str) -> Row | None:
    """The newest report published by the cutoff replaces older ones, even if still pending."""
    seen = [gated(r, as_of) for r in rows if r["reported_on"] <= as_of]
    return max(seen, key=lambda r: (str(r["reported_on"]), str(r["report_id"])), default=None)


class Evidence:
    def __init__(self, root: Path = DATASET) -> None:
        self.scopes = self._group(table("case_scopes", root), "case_id")
        self.deliveries = self._group(table("delivery_report", root), "scope_id")
        self.outcomes = self._group(table("outcome_reports", root), "delivery_id")
        self.secondary = self._group(table("secondary_reports", root), "delivery_id")
        self.ads = {r["ad_id"]: r for r in table("ads", root)}
        self.tests = table("ab_tests", root)
        self.limits = table("ad_limits", root)
        self.segments = table("video_segment_metrics", root)

    @staticmethod
    def _group(rows: list[Row], key: str) -> dict[str, list[Row]]:
        grouped: dict[str, list[Row]] = defaultdict(list)
        for row in rows:
            grouped[row[key]].append(row)
        return grouped

    def results(self, request: dict[str, str]) -> list[Result]:
        found = []
        for scope in self.scopes.get(request["case_id"], []):
            if scope["eligible"] != 1:
                continue
            by_ad: dict[str, list[Row]] = defaultdict(list)
            for delivery in self.deliveries.get(scope["scope_id"], []):
                ad = self.ads[delivery["ad_id"]]
                own = ad["ad_source"] == "campaign" and ad["campaign_id"] == request["campaign_id"]
                if own and delivery["delivery_date"] <= request["as_of"]:
                    by_ad[delivery["ad_id"]].append(delivery)
            found += [self._result(ad, runs, request) for ad, runs in by_ad.items()]
        return found

    def _result(self, ad: str, runs: list[Row], request: dict[str, str]) -> Result:
        sources = [r["delivery_id"] for r in runs]
        counts: list[Row | None] = []
        rates: list[Row | None] = []
        for run in runs:
            outcome = [
                r
                for r in self.outcomes.get(run["delivery_id"], [])
                if r["stage"] == "outcome" and r["event"] == request["success_event"]
            ]
            rate = [
                r
                for r in self.secondary.get(run["delivery_id"], [])
                if r["metric"] == request["secondary_metric"]
            ]
            counts.append(_latest(outcome, request["as_of"]))
            rates.append(_latest(rate, request["as_of"]))
        sources += [r["report_id"] for r in [*counts, *rates] if r]
        outcomes = None
        if all(c and c["count"] is not None for c in counts):
            outcomes = sum(c["count"] for c in counts if c)
        bottom = sum(r["denominator"] or 0 for r in rates if r)
        secondary = None
        if all(r and r["numerator"] is not None for r in rates) and bottom:
            secondary = 100 * sum(r["numerator"] for r in rates if r) / bottom
        spend = sum(r["spend_usd"] for r in runs)
        return Result(ad, runs[0]["scope_id"], spend, outcomes, secondary, tuple(sources))


def case_file(request: dict[str, str], evidence: Evidence, root: Path = DATASET) -> dict[str, Any]:
    """Everything a model may see about one request, cut off at the decision date."""
    as_of = request["as_of"]
    scopes = evidence.scopes.get(request["case_id"], [])
    runs = [
        r
        for s in scopes
        for r in evidence.deliveries.get(s["scope_id"], [])
        if r["delivery_date"] <= as_of
    ]
    delivered = {r["delivery_id"] for r in runs}
    ads = {r["ad_id"] for r in runs}
    scope_ids = {s["scope_id"] for s in scopes}
    brief = root / "campaign_briefs"
    return {
        "request": {k: v for k, v in request.items() if v},
        "brief": _brief(brief, request["campaign_id"]),
        "scopes": scopes,
        "ads": [evidence.ads[a] for a in sorted(ads)],
        "results": [vars(r) for r in evidence.results(request)],
        "deliveries": runs,
        "outcome_reports": _published(evidence.outcomes, delivered, as_of),
        "secondary_reports": _published(evidence.secondary, delivered, as_of),
        "ab_tests": [
            t for t in evidence.tests if t["delivery_id"] in delivered and t["reported_on"] <= as_of
        ],
        "ad_limits": [
            x
            for x in evidence.limits
            if x["scope_id"] in scope_ids and max(x["reported_on"], x["effective_on"]) <= as_of
        ],
        "video_segments": [
            x
            for x in evidence.segments
            if x["delivery_id"] in delivered and x["reported_on"] <= as_of
        ],
    }


def _published(rows: dict[str, list[Row]], delivered: set[str], as_of: str) -> list[Row]:
    return [
        gated(r, as_of)
        for d in sorted(delivered)
        for r in rows.get(d, [])
        if r["reported_on"] <= as_of
    ]


def _brief(folder: Path, campaign_id: str) -> str:
    marker = f"`{campaign_id}`"
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if marker in text:
            return text
    return ""


def record_ids(records: dict[str, Any]) -> set[str]:
    """Every ID that belongs to this case. Nothing else may be cited."""
    keys = {
        "scopes": "scope_id",
        "ads": "ad_id",
        "deliveries": "delivery_id",
        "outcome_reports": "report_id",
        "secondary_reports": "report_id",
        "ab_tests": "comparison_id",
        "ad_limits": "limit_id",
        "video_segments": "segment_report_id",
    }
    found = {str(row[key]) for section, key in keys.items() for row in records[section]}
    return found | {records["request"]["case_id"], records["request"]["campaign_id"]}
