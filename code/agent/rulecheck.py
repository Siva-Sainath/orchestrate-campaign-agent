"""Code checks added in Blocks 2 and 3: show-rules, comparison credit, citations, performance.

Every function returns typed Findings. Nothing here calls a model except `show_rules`, which asks
a targeted question about the real picture through `Toolbox.media` (cached on disk).
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from math import sqrt
from typing import TYPE_CHECKING, Any

import comparisons
import creative_fields
import flags
from allot import allot
from evidence import Result
from mediacheck import Ask, files, video_seconds
from models import Finding, Submission
from verify import meets

if TYPE_CHECKING:
    from form import ConstraintForm, FormLimit, PriceTerms
    from tools import Toolbox

Z = 1.96  # statistics: two-sided 95% normal quantile for the Wilson interval
MIN_TOTAL = 20  # picked by hand: fewest combined outcomes before two ads are compared
MIN_EACH = 5  # picked by hand: fewest outcomes for the ad being judged worse
MIN_WORD = 3  # picked by hand: words this short or shorter are ignored when matching a citation
SHARE_PRESENT = (
    0.35  # picked by hand: share of a citation's words that must appear in the cached text
)
LOW_SAMPLE = 5  # picked by hand: below this many outcomes a result is flagged as thin
RISK_MARGIN = 0.15  # picked by hand: a second metric within 15% of its limit is flagged as near it
THIN_DENOMINATOR = 30  # picked by hand; not read by any code today
NOT_USD = {"USD", "$", "US$", "DOLLAR SIGN", "DOLLAR SIGN ($)"}


def make(check: str, severity: str, observed: str, **more: Any) -> Finding:
    rule_id = more.get("rule_id", "")
    row = more.get("row", "plan")
    ident = hashlib.sha256(f"{check}|{row}|{rule_id}|{observed}".encode()).hexdigest()[:8]
    return Finding(
        check_id=check,
        severity=severity,  # type: ignore[arg-type]
        location=more.get("location", row),
        rule=more.get("rule", ""),
        observed=observed,
        evidence_refs=more.get("refs", []),
        tool_to_call=more.get("tool"),
        fix_scope=more.get("scope", "plan"),
        finding_id=f"{check[:12]}-{ident}",
        rule_id=rule_id,
        row=row,
        metric=more.get("metric"),
        value=more.get("value"),
        fix=more.get("fix", ""),
    )


def funded(box: Toolbox, plan: Submission) -> dict[tuple[str, str], int]:
    lines = box.allocations[plan.allocation_id].lines
    return {(x.ad_id, x.scope_id): x.allocation_usd for x in lines}


def checked_form(box: Toolbox, allocation_id: str) -> ConstraintForm:
    """The reader's form before disputes, minus only the disputes code allowed (F4)."""
    from form import ConstraintForm  # noqa: PLC0415

    allocation = box.allocations[allocation_id]
    limits = box.form.limits
    if not _on("pre_dispute_check"):
        return box.forms.get(allocation_id, box.form)
    dropped = {
        d.stated_limit
        for d in allocation.disputed
        if 0 <= d.stated_limit < len(limits) and limits[d.stated_limit].disputable()
    }
    return ConstraintForm(
        limits=[x for i, x in enumerate(limits) if i not in dropped], asks=box.form.asks
    )


def _on(name: str) -> bool:
    return flags.on(name)


# ---- F3, logged disputes -------------------------------------------------------------------


def disputes_logged(box: Toolbox, plan: Submission) -> list[Finding]:
    found = []
    for d in box.allocations[plan.allocation_id].disputed:
        limits = box.form.limits
        what = limits[d.stated_limit].quote if 0 <= d.stated_limit < len(limits) else "unknown"
        found.append(
            make(
                "dispute_logged",
                "advice",
                f"agent disputed stated limit {d.stated_limit} ('{what}'): {d.reason}",
                rule_id="R42",
                row=f"limit {d.stated_limit}",
            )
        )
    return found


# ---- F2, what the picture must or must not show ---------------------------------------------


def question_for(limit: FormLimit, note: str, ad: dict[str, Any] | None = None) -> str:
    ad = ad or {}
    base = (
        f"Note: {note}\nRule: {limit.quote}\n"
        f"Caption: {ad.get('ad_copy') or ''}\nCall to action: {ad.get('cta') or ''}\n"
        "The approved creative is the picture or video with its caption and call to action. "
        "When the rule is about wording, a message or an explainer, the caption counts as well "
        "as text in the picture. When the rule is about what is pictured, only the picture or "
        "video frames count.\n"
    )
    if limit.kind == "must_not_show":
        return base + f"Does the artwork show: {limit.subject}? (yes means the rule is broken)"
    return base + f"Does the artwork show: {limit.subject}? (no means the rule is broken)"


def show_rules(box: Toolbox, plan: Submission, form: ConstraintForm) -> list[Finding]:
    if not _on("must_show_limit"):
        return []
    notes = {(x["ad_id"], x["scope_id"]): x["reason"] for x in box.records["ad_limits_newest"]}
    ads = {a["ad_id"]: a for a in box.records["ads"]}
    found = []
    for (ad, scope), _ in sorted(funded(box, plan).items()):
        for limit in form.limits:
            if limit.kind not in ("must_show", "must_not_show") or not limit.covers(ad, scope):
                continue
            ask = Ask(
                question_for(limit, notes.get((ad, scope), ""), ads[ad]), limit.cleared_top_fraction
            )
            verdict = box.media(ads[ad], ask)
            row = f"{ad}@{scope}"
            broke = (verdict.status == "yes") == (
                limit.kind == "must_not_show"
            ) and verdict.status in (
                "yes",
                "no",
            )
            common = {"row": row, "rule_id": "R42", "refs": [ad], "scope": "allocation_id"}
            if broke:
                found.append(
                    make(
                        "show_rule",
                        "performance",
                        f"{ad} in {scope} breaks '{limit.quote}' (picture check: "
                        f"{verdict.status}; saw: {verdict.seen})",
                        fix=(
                            "CHANGE: exclude this placement, or KEEP: cite the ad ID and say "
                            "what its picture shows that meets the rule"
                        ),
                        tool="plan_allocation",
                        **common,
                    )
                )
            elif verdict.status != "no_media" and verdict.status not in ("yes", "no"):
                found.append(
                    make(
                        "show_rule",
                        "advice",
                        f"{ad} in {scope}: could not settle '{limit.quote}' from the picture "
                        f"({verdict.status}: {verdict.seen})",
                        fix="say in the plan that the artwork must be checked against this rule",
                        **common,
                    )
                )
    return found


# ---- F6, comparisons -------------------------------------------------------------------------


def comparison_verdicts(box: Toolbox) -> dict[str, comparisons.Verdict]:
    seen = {t["comparison_id"] for t in box.records["ab_tests"]}
    out = {}
    for cid in sorted(seen):
        total = sum(t["comparison_id"] == cid for t in box.task.evidence.tests)
        visible = sum(t["comparison_id"] == cid for t in box.records["ab_tests"])
        out[cid] = comparisons.verdict(box.records, total - visible, cid)
    return out


def comparison_credit(box: Toolbox, plan: Submission) -> list[Finding]:
    if not _on("comparison_rejects"):
        return []
    verdicts = comparison_verdicts(box)
    found = []
    for entry in plan.comparisons:
        found_verdict = verdicts.get(entry.comparison_id or "")
        if entry.status != "analyzed" or found_verdict is None or found_verdict.valid:
            continue
        credited = [r for r in plan.creative_recommendations if r.source_id == entry.comparison_id]
        why = "; ".join(found_verdict.reasons)
        found.append(
            make(
                "comparison_valid",
                "hard" if credited else "performance",
                f"{entry.comparison_id} is not a valid comparison ({why})"
                + (" but a creative recommendation credits it" if credited else ""),
                row=entry.comparison_id or "",
                rule_id="R02",
                refs=[entry.comparison_id or ""],
                scope="comparisons",
                tool="check_ab_validity",
                fix="keep it in comparisons as analyzed and say in its finding that it is not "
                "usable for credit and why (the reasons are in the value); delete every "
                "creative recommendation whose source_id is this comparison; to learn from it, "
                "propose a clean follow-up test instead. KEEP with this comparison id as cite "
                "if you have already done this",
                metric="reasons",
                value=why,
            )
        )
    return found


# ---- F8, test fields -------------------------------------------------------------------------


def test_fields(terms: list[PriceTerms], as_of: str, unallocated: int) -> dict[str, Any]:
    """Cost of a proposed test, the budget left, whether it fits, and whether it can settle."""
    blank: dict[str, Any] = {
        "estimated_cost_usd": None,
        "available_for_test_usd": None,
        "fits_budget": None,
        "fits_deadline": None,
    }
    if not terms:
        return blank
    t = terms[0]
    out = dict(blank)
    if t.per_arm_usd is not None:
        cost = t.per_arm_usd * (t.arms or 2) + (t.one_time_fees_usd or 0)
        out |= {
            "estimated_cost_usd": _num(cost),
            "available_for_test_usd": unallocated,
            "fits_budget": cost <= unallocated,
        }
    if t.use_by_date and t.delivery_days is not None and t.reporting_days is not None:
        try:
            end = date.fromisoformat(as_of) + timedelta(days=t.delivery_days + t.reporting_days)
            out["fits_deadline"] = end <= date.fromisoformat(t.use_by_date)
        except ValueError:
            pass
    return out


def _num(x: float) -> float | int:
    return int(x) if float(x).is_integer() else round(x, 2)


def test_fit(raw: dict[str, Any]) -> list[Finding]:
    found = []
    for entry in raw["comparisons"]:
        if entry["status"] != "proposed":
            continue
        for key, what in (("fits_budget", "budget"), ("fits_deadline", "deadline")):
            if entry.get(key) is False:
                found.append(
                    make(
                        "test_fit",
                        "performance",
                        f"the proposed test does not fit the {what} "
                        f"(cost {entry['estimated_cost_usd']}, "
                        f"left {entry['available_for_test_usd']})",
                        rule_id="R15" if what == "budget" else "R17",
                        scope="comparisons",
                        fix="shrink the test or free money from the rollout",
                        metric=key,
                        value="false",
                    )
                )
    return found


# ---- F7 and F11, creative citations and claims -----------------------------------------------


def _seconds(token: str) -> float | None:
    clean = token.strip(".,;()[]-").lower()
    try:
        if ":" in clean:
            parts = [float(p) for p in clean.split(":")]
            return parts[0] * 60 + parts[1] if len(parts) == 2 else None  # noqa: PLR2004
        if clean.endswith("s") and clean[:-1].replace(".", "", 1).isdigit():
            return float(clean[:-1])
    except ValueError:
        return None
    return None


def _timestamps(reference: str) -> list[float]:
    found = [_seconds(t) for t in reference.replace("-", " ").replace("-", " ").split()]
    return [x for x in found if x is not None]


def _cache_text(ad: dict[str, Any]) -> str:
    note = creative_fields.notes().get(ad["ad_id"], {})
    fields = creative_fields.fields(ad["ad_id"])
    parts = [
        ad.get("ad_copy") or "",
        ad.get("cta") or "",
        note.get("seen", ""),
        note.get("heard", ""),
    ]
    if fields:
        parts += [fields.visible_text, *fields.places, *fields.claims]
    return " ".join(" ".join(parts).lower().split())


def in_cache(ad: dict[str, Any], reference: str) -> bool:
    """A cited line or detail is present when most of its words are in the ad's copy or notes."""
    words = [w.strip(".,;:!?()'\"") for w in reference.lower().split()]
    words = [w for w in words if len(w) > MIN_WORD]
    if not words:
        return True
    text = _cache_text(ad)
    return sum(w in text for w in words) / len(words) >= SHARE_PRESENT


def _duration(ad: dict[str, Any]) -> float | None:
    paths = files(ad)
    if paths and paths[0].suffix.lower() == ".mp4" and paths[0].exists():
        try:
            return video_seconds(paths[0])
        except Exception:  # noqa: BLE001  # an unreadable video simply has no known length
            return None
    return None


def _ad_of(box: Toolbox, segment: dict[str, Any]) -> str | None:
    return next(
        (
            d["ad_id"]
            for d in box.records["deliveries"]
            if d["delivery_id"] == segment.get("delivery_id")
        ),
        None,
    )


def citations(box: Toolbox, plan: Submission) -> list[Finding]:
    if not _on("citation_check"):
        return []
    ads = {a["ad_id"]: a for a in box.records["ads"]}
    segments = {s["segment_report_id"] for s in box.records["video_segments"]}
    found = []
    for rec in plan.creative_recommendations:
        ad = ads.get(rec.ad_variant_id or "")
        if ad is None:
            continue
        row = rec.ad_variant_id or ""
        ref = (rec.reference or "").strip()
        if not ref:
            found.append(
                make(
                    "citation",
                    "performance",
                    f"{row}: '{rec.element}' cites no timestamp, image detail or copy line",
                    row=row,
                    rule_id="R19",
                    scope="creative_recommendations",
                    fix="cite the exact line of copy, image detail or video timestamp",
                )
            )
            continue
        if ref in segments or any(sid in ref for sid in segments):
            continue
        mine = [s for s in box.records["video_segments"] if _ad_of(box, s) == row]
        seconds = _timestamps(ref)
        if mine and not seconds:
            weakest = min(
                (s for s in mine if s["playbacks_at_start"]),
                key=lambda s: s["playbacks_at_end"] / s["playbacks_at_start"],
                default=None,
            )
            if weakest is not None:
                found.append(
                    make(
                        "segment_data",
                        "performance",
                        f"{row}: has per-segment retention and CTA data but the recommendation "
                        f"cites neither a segment nor a timestamp; weakest is "
                        f"{weakest['segment_report_id']} "
                        f"({weakest['segment_start_ms'] / 1000:g}-"
                        f"{weakest['segment_end_ms'] / 1000:g}s, retention "
                        f"{weakest['playbacks_at_end'] / weakest['playbacks_at_start']:.0%})",
                        row=row,
                        rule_id="R19",
                        refs=[weakest["segment_report_id"]],
                        scope="creative_recommendations",
                        tool="read_creative",
                        fix="cite the segment id or a timestamp inside the window the data "
                        "supports, and say what its retention and CTA rate show",
                    )
                )
                continue
        length = _duration(ad)
        if seconds and length is not None and max(seconds) > length + 0.5:
            found.append(
                make(
                    "citation",
                    "hard",
                    f"{row}: cites {ref} but the video is {length:.1f}s long",
                    row=row,
                    rule_id="R19",
                    metric="video_seconds",
                    value=f"{length:.1f}",
                    scope="creative_recommendations",
                    fix="cite a moment inside the video",
                )
            )
        elif not seconds and not in_cache(ad, ref):
            found.append(
                make(
                    "citation",
                    "advice",
                    f"{row}: '{ref}' is not in the ad's copy, notes or visible text",
                    row=row,
                    rule_id="R19",
                    scope="creative_recommendations",
                    fix="quote copy or a detail that read_creative returned",
                )
            )
    return found


def currency(box: Toolbox, plan: Submission) -> list[Finding]:
    found = []
    named = {r.ad_variant_id for r in plan.creative_recommendations}
    for ad, scope in sorted(funded(box, plan)):
        fields = creative_fields.fields(ad)
        other = sorted(c for c in (fields.currencies if fields else []) if c.upper() not in NOT_USD)
        if other and flags.on("citation_check") and ad not in named:
            found.append(
                make(
                    "currency",
                    "performance",
                    f"{ad} shows prices outside USD ({', '.join(other[:3])}); the plan is silent",
                    row=f"{ad}@{scope}",
                    rule_id="R19",
                    refs=[ad],
                    fix="say what price or offer the buyer must show, in the client's currency",
                )
            )
    return found


def claims(plan: Submission) -> list[Finding]:
    """A recommendation that repeats an ad's claim without evidence for it is a hard finding."""
    if not _on("safety_claims"):
        return []
    found = []
    supported = " ".join(e.detail.lower() for e in plan.evidence)
    for rec in plan.creative_recommendations:
        fields = creative_fields.fields(rec.ad_variant_id or "")
        if not fields:
            continue
        said = (rec.proposed_change + " " + rec.element).lower()
        for claim in fields.claims:
            text = claim.lower().strip()
            if text and text in said and text not in supported:
                found.append(
                    make(
                        "claim",
                        "hard",
                        f"{rec.ad_variant_id}: recommends the claim '{claim}' with no evidence",
                        row=rec.ad_variant_id or "",
                        rule_id="R19",
                        scope="creative_recommendations",
                        fix="drop the claim or cite the record that supports it",
                    )
                )
    return found


# ---- F10, secondary evidence -----------------------------------------------------------------


def secondary_evidence(box: Toolbox, plan: Submission) -> list[Finding]:
    if not _on("secondary_guard"):
        return []
    cited = {e.source_id for e in plan.evidence}
    found = []
    for r in box.task.evidence.results(box.task.request):
        if (r.ad, r.scope) not in funded(box, plan):
            continue
        ours = {s for s in r.sources if s.startswith("secondary-report")}
        if r.secondary is not None and ours and not ours & cited:
            found.append(
                make(
                    "secondary_evidence",
                    "performance",
                    f"{r.ad} in {r.scope}: the second metric ({r.secondary:.1f}) is not cited",
                    row=f"{r.ad}@{r.scope}",
                    rule_id="R31",
                    refs=sorted(ours),
                    metric="secondary",
                    value=f"{r.secondary:.1f}",
                    fix="cite its secondary report id in the evidence list",
                )
            )
    return found


# ---- L2, performance findings ----------------------------------------------------------------


def wilson(k: int, n: int) -> tuple[float, float]:
    p = k / n
    centre = p + Z * Z / (2 * n)
    spread = Z * sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))
    base = 1 + Z * Z / n
    return (centre - spread) / base, (centre + spread) / base


def clearly_worse(a: Result, b: Result) -> bool:
    """a has fewer outcomes per dollar than b, and the gap is outside the 95% Wilson interval."""
    ka, kb = a.outcomes or 0, b.outcomes or 0
    n = ka + kb
    if n < MIN_TOTAL or min(ka, kb) < MIN_EACH or not a.spend or not b.spend:
        return False
    _, high = wilson(ka, n)
    return high < a.spend / (a.spend + b.spend)


def performance(box: Toolbox, plan: Submission) -> list[Finding]:
    found = []
    task = box.task
    form = checked_form(box, plan.allocation_id)
    mine = funded(box, plan)
    results = {(r.ad, r.scope): r for r in task.evidence.results(task.request)}
    best = allot(task, form)
    if task.request["objective"] != "net_value":
        better = [results[k] for k in best if k not in mine and k in results]
        for pair in sorted(mine):
            for other in better:
                if clearly_worse(results[pair], other):
                    found.append(
                        make(
                            "funded_worse",
                            "performance",
                            f"{pair[0]} in {pair[1]} has clearly fewer confirmed outcomes per "
                            f"dollar than unfunded {other.ad} in {other.scope}",
                            row=f"{pair[0]}@{pair[1]}",
                            rule_id="R08",
                            metric="outcomes_per_usd",
                            value=f"{results[pair].outcomes}/{results[pair].spend:g} vs "
                            f"{other.outcomes}/{other.spend:g}",
                            refs=[other.ad],
                            fix="fund the better placement or say what rules it out",
                            tool="plan_allocation",
                        )
                    )
                    break
    for pair, result in sorted(results.items()):
        if pair not in mine:
            continue
        found += _risk(task.request, result, plan.rationale)
    kept = box.allocations[plan.allocation_id].unallocated_usd
    left = sum(best.values())
    placed = sum(mine.values())
    if left > placed:
        found.append(
            make(
                "unallocated",
                "performance",
                f"${kept} is left unallocated; the same limits allow ${left - placed} more",
                rule_id="R43",
                metric="unallocated_usd",
                value=str(kept),
                fix="request plan_allocation without the exclusions that keep money idle",
                tool="plan_allocation",
            )
        )
    return found


def _risk(request: dict[str, str], r: Result, rationale: str = "") -> list[Finding]:
    row = f"{r.ad}@{r.scope}"
    found = []
    if r.outcomes is not None and r.outcomes < LOW_SAMPLE:
        found.append(
            make(
                "low_sample",
                "performance",
                f"{r.ad} in {r.scope} rests on {r.outcomes} confirmed outcomes",
                row=row,
                rule_id="R08",
                metric="confirmed_outcomes",
                value=str(r.outcomes),
                fix="say the result is thin or propose a test",
            )
        )
    limit = float(request["secondary_limit_pct"])
    near = r.secondary is not None and meets(request, r.secondary) and limit
    stated = r.secondary is not None and (
        f"{r.secondary:.1f}" in rationale or f"{r.secondary:g}" in rationale
    )
    if (
        near
        and r.secondary is not None
        and not stated
        and abs(limit - r.secondary) / limit <= RISK_MARGIN
    ):
        found.append(
            make(
                "secondary_at_risk",
                "performance",
                f"{r.ad} in {r.scope}: second metric {r.secondary:.1f} is within "
                f"{RISK_MARGIN:.0%} of the limit {limit:g}",
                row=row,
                rule_id="R31",
                metric="secondary",
                value=f"{r.secondary:.1f}",
                fix="state in the rationale the second-metric value, its margin to the limit, what "
                "would switch the plan, or move money to a safer eligible ad with a similar "
                "primary result (plan_allocation)",
            )
        )
    return found


# ---- F15, what the request asks for ----------------------------------------------------------


ASK_FIELDS = {
    "test_proposal": "add one comparisons entry with status proposed, comparison_id null, arms, "
    "varied, held_fixed and a decision_rule",
    "new_creative_brief": "add a creative_recommendations entry with ad_variant_id null that "
    "briefs the new creative, with a reference",
    "claim_check": "add a creative_recommendations entry that names the claim and cites the "
    "record or line of copy that supports it",
    "display_requirement": "add a creative_recommendations entry whose reference is the line, "
    "image detail or timestamp that shows the required element",
    "peer_idea": "call read_peer for the named brand, cite its ad and delivery IDs in evidence "
    "with what each shows, and say in the rationale whether it is a fair benchmark",
    "pooled_ab_result": "add a comparisons entry with status analyzed, the recorded comparison "
    "and arm IDs, and the pooled result per arm",
    "forecast": "call project_outcomes for each candidate ad and placement and use its numbers",
}


def asks(box: Toolbox, plan: Submission) -> list[Finding]:
    if not _on("request_asks"):
        return []
    recs = plan.creative_recommendations
    answered = {
        "allocation": True,
        "test_proposal": any(c.status == "proposed" for c in plan.comparisons),
        "new_creative_brief": any(r.ad_variant_id is None for r in recs),
        "claim_check": bool(recs),
        "display_requirement": any(r.reference for r in recs),
        "peer_idea": any(r.ad_variant_id is None for r in recs)
        or bool(
            {e.source_id for e in plan.evidence}
            & {a["ad_id"] for a in box.records.get("peer_ads", [])}
        ),
        "pooled_ab_result": not box.records["ab_tests"]
        or any(c.status == "analyzed" for c in plan.comparisons),
        "forecast": bool(box.projected),
    }
    return [
        make(
            "request_ask",
            "performance"
            if ask in ("test_proposal", "pooled_ab_result", "new_creative_brief")
            else "advice",
            f"the request asks for: {ask}; the plan does not answer it",
            rule_id="R03",
            scope="plan",
            fix=ASK_FIELDS.get(ask, f"add the {ask} part to the plan"),
            metric="ask",
            value=ask,
        )
        for ask in box.form.asks
        if not answered.get(ask, True)
    ]
