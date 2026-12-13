"""What the review loop did, per finding type, from a run trace. Free: no model call.

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/loop_ablation.py RUN.trace.jsonl

For every case that had a second round, each finding of round 0 is FIXED (gone in round 1), DELETED
(gone because the item it names was removed from the plan, not repaired) or IGNORED (still there).
Offline evaluator only: it reads a finished trace and never feeds anything back to the agent.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def load(
    path: Path,
) -> tuple[dict[tuple[str, int], dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    reviews: dict[tuple[str, int], dict[str, Any]] = {}
    plans: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec.get("stage") == "review":
            reviews[rec["case"], int(rec["turn"])] = rec
        elif rec.get("stage") == "tool" and rec.get("tool") == "submit_plan":
            try:
                plans[rec["case"]].append(json.loads(rec["args"]))
            except (TypeError, json.JSONDecodeError):
                continue
    return reviews, plans


def _items(plan: dict[str, Any]) -> set[str]:
    """Names the plan still carries: recommendation ads, comparison ids, evidence ids."""
    found = {str(r.get("ad_variant_id")) for r in plan.get("creative_recommendations", [])}
    found |= {str(c.get("comparison_id")) for c in plan.get("comparisons", [])}
    return found


def classify(
    reviews: dict[tuple[str, int], dict[str, Any]], plans: dict[str, list[dict[str, Any]]]
) -> Counter[tuple[str, str, str]]:
    out: Counter[tuple[str, str, str]] = Counter()
    for (case, turn), first in sorted(reviews.items()):
        second = reviews.get((case, turn + 1))
        if turn != 0 or second is None or len(plans.get(case, [])) < 2:  # noqa: PLR2004
            continue
        later = {(f["check_id"], f["location"]) for f in second["findings"]}
        kept_items = _items(plans[case][1])
        for f in first["findings"]:
            key = (f["check_id"], f["location"])
            if key in later:
                verdict = "ignored"
            elif f["location"].split("@")[0] not in kept_items and f["check_id"] in (
                "citation",
                "claim",
                "comparison_valid",
                "segment_data",
                "currency",
            ):
                verdict = "deleted"
            else:
                verdict = "fixed"
            out[f["check_id"], f["severity"], verdict] += 1
    return out


def table(counts: Counter[tuple[str, str, str]]) -> str:
    types = sorted({(c, s) for c, s, _ in counts})
    lines = [
        "| finding | severity | first draft | fixed | deleted | ignored |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for check, severity in types:
        n = {v: counts[check, severity, v] for v in ("fixed", "deleted", "ignored")}
        cells = [check, severity, sum(n.values()), n["fixed"], n["deleted"], n["ignored"]]
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table(classify(*load(Path(sys.argv[1])))))
