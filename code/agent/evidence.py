"""Turn the database into per-ad, per-placement results visible on the decision date."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import flags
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
    limits = [
        x
        for x in evidence.limits
        if x["scope_id"] in scope_ids and max(x["reported_on"], x["effective_on"]) <= as_of
    ]
    return {
        "request": {k: v for k, v in request.items() if v},
        "brief": _brief(brief, request["campaign_id"], as_of),
        "scopes": scopes,
        "ads": [evidence.ads[a] for a in sorted(ads)],
        "results": [vars(r) for r in evidence.results(request)],
        "deliveries": runs,
        "outcome_reports": _published(evidence.outcomes, delivered, as_of),
        "secondary_reports": _published(evidence.secondary, delivered, as_of),
        "ab_tests": [
            t for t in evidence.tests if t["delivery_id"] in delivered and t["reported_on"] <= as_of
        ],
        "ad_limits": limits,
        "ad_limits_newest": newest_notes(limits, as_of),
        "video_segments": [
            x
            for x in evidence.segments
            if x["delivery_id"] in delivered and x["reported_on"] <= as_of
        ],
    }


def peer_file(request: dict[str, str], evidence: Evidence, brand: str) -> dict[str, Any]:
    """Peer ads (other advertisers') whose brand contains `brand`, with their deliveries and reports
    published by as_of, and code-computed facts on how they differ from the client's own results.
    Peers are for ideas and benchmarks. They are never fundable. An empty brand lists the peers."""
    as_of = request["as_of"]
    peers = [a for a in evidence.ads.values() if a["ad_source"] == "peer"]
    wanted = brand.strip().lower().replace("\u2019", "'")
    chosen = [
        a for a in peers if wanted and wanted in str(a["brand"]).lower().replace("\u2019", "'")
    ]
    if not chosen:
        return {"peers": [{"ad_id": a["ad_id"], "brand": a["brand"]} for a in peers]}
    scopes = {s["scope_id"]: s for rows in evidence.scopes.values() for s in rows}
    own = evidence.scopes.get(request["case_id"], [])
    found = []
    for ad in chosen:
        runs = [
            r
            for rows in evidence.deliveries.values()
            for r in rows
            if r["ad_id"] == ad["ad_id"] and r["delivery_date"] <= as_of
        ]
        delivered = {r["delivery_id"] for r in runs}
        outcomes = _published(evidence.outcomes, delivered, as_of)
        secondary = _published(evidence.secondary, delivered, as_of)
        events = sorted({o["event"] for o in outcomes})
        found.append(
            {
                "ad": {k: ad[k] for k in ("ad_id", "ad_copy", "cta", "brand", "ad_source")},
                "deliveries": [
                    {
                        **r,
                        "scope": {
                            k: (scopes.get(r["scope_id"]) or {}).get(k)
                            for k in ("scope_id", "country", "region", "audience", "platform")
                        },
                    }
                    for r in runs
                ],
                "outcome_reports": outcomes,
                "secondary_reports": secondary,
                "facts_by_code": {
                    "peer_events": events,
                    "client_success_event": request["success_event"],
                    "peer_reports_the_client_success_event": request["success_event"] in events,
                    "peer_dates": sorted({r["delivery_date"] for r in runs}),
                    "peer_platforms": sorted(
                        {str((scopes.get(r["scope_id"]) or {}).get("platform")) for r in runs}
                    ),
                    "client_platforms": sorted({str(s["platform"]) for s in own}),
                    "secondary_windows_days": sorted(
                        {r["window_days"] for r in secondary if r.get("window_days") is not None}
                    ),
                    "measurement_definitions": sorted(
                        {
                            str(o["measurement_definition"])
                            for o in outcomes
                            if o["measurement_definition"]
                        }
                    ),
                },
            }
        )
    return {"peers": found}


def _published(rows: dict[str, list[Row]], delivered: set[str], as_of: str) -> list[Row]:
    return [
        gated(r, as_of)
        for d in sorted(delivered)
        for r in rows.get(d, [])
        if r["reported_on"] <= as_of
    ]


def _after(line: str, as_of: str) -> bool:
    """True when the line carries an ISO date later than the decision date."""
    for token in line.split():
        try:
            if date.fromisoformat(token.strip(".,;:()[]*`'\"")) > date.fromisoformat(as_of):
                return True
        except ValueError:
            continue
    return False


def _brief(folder: Path, campaign_id: str, as_of: str = "9999-12-31") -> str:
    """The brief with every line dated after as_of dropped (no brief has one today; F12)."""
    marker = f"`{campaign_id}`"
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if marker in text:
            if not flags.on("pending_and_as_of"):
                return text
            return "\n".join(x for x in text.splitlines() if not _after(x, as_of))
    return ""


def newest_notes(limits: list[Row], as_of: str) -> list[Row]:
    """The one note in effect per ad and placement: newest report, then newest effective date.

    Same ordering as rules.current_limit, so the reader and the money rules read the same note.
    """
    best: dict[tuple[str, str], Row] = {}

    def rank(x: Row) -> tuple[Any, ...]:
        return (
            x["reported_on"],
            x["effective_on"],
            x["remaining_capacity"] == 0,
            -(x["max_spend_usd"] or 0),
        )

    for x in limits:
        if max(x["reported_on"], x["effective_on"]) > as_of:
            continue
        key = (x["scope_id"], x["ad_id"])
        if key not in best or rank(x) > rank(best[key]):
            best[key] = x
    return sorted(best.values(), key=lambda x: (x["scope_id"], x["ad_id"]))


def segment_stats(segments: list[Row]) -> list[dict[str, Any]]:
    """Per segment, computed here and never by a model (F13).

    retention = playbacks_at_end / playbacks_at_start; cta_rate = cta_clicks / playbacks_at_start.
    The window is in seconds from the start of the linked original video.
    """
    found = []
    for x in sorted(segments, key=lambda x: (x["delivery_id"], x["segment_start_ms"])):
        start, end = x["playbacks_at_start"], x["playbacks_at_end"]
        clicks = x["cta_clicks"]
        found.append(
            {
                "segment_report_id": x["segment_report_id"],
                "delivery_id": x["delivery_id"],
                "window_start_s": x["segment_start_ms"] / 1000,
                "window_end_s": x["segment_end_ms"] / 1000,
                "playbacks_at_start": start,
                "playbacks_at_end": end,
                "retention": round(end / start, 4) if start else None,
                "cta_clicks": clicks,
                "cta_click_rate": round(clicks / start, 4)
                if start and clicks is not None
                else None,
                "reported_on": x["reported_on"],
            }
        )
    return found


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
    keys |= {
        "peer_ads": "ad_id",
        "peer_deliveries": "delivery_id",
        "peer_outcomes": "report_id",
        "peer_secondary": "report_id",
        "peer_scopes": "scope_id",
    }
    found = {str(row[key]) for section, key in keys.items() for row in records.get(section, [])}
    return found | {records["request"]["case_id"], records["request"]["campaign_id"]}
