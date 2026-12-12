"""L6: how the plan was reached, read from the case's trace. Same fields for every design.

Trace rows used: kind "tool" (tool, args, output), kind "context" (text given to the model),
kind "check" (the design checked a draft before submitting), stage "sent_back" and "not_decided".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

WEIGHTS = {"retrieval": 0.4, "checked": 0.2, "citations": 0.2, "first_time": 0.2}
ID = re.compile(r"[A-Za-z][A-Za-z-]*_\d+")
REPAIRED = 0.5
READS_BACK = ("json.load", "read_text", "cat plan.json")


def checked(events: list[dict[str, Any]]) -> bool:
    """A design either records its own check, or its shell command read the saved plan back."""
    return any(e.get("kind") == "check" for e in events) or any(
        e.get("tool") == "bash"
        and "plan.json" in str(e.get("args"))
        and any(r in str(e.get("args")) for r in READS_BACK)
        for e in events
    )


@dataclass(frozen=True)
class Facts:
    needed: set[str]
    known: set[str]
    cited: set[str]


def ids_read(events: list[dict[str, Any]], known: set[str]) -> set[str]:
    """Record IDs that appeared, as whole tokens, in anything the model was shown."""
    shown = (
        str(e.get("output") or e.get("text") or "")
        for e in events
        if e.get("kind") in ("tool", "context")
    )
    return {token for text in shown for token in ID.findall(text)} & known


def needed_ids(records: dict[str, Any], results: list[Any]) -> set[str]:
    """The records the decision depends on, from gated data."""
    pairs = {(r.ad, r.scope) for r in results}
    sources = {s for r in results for s in r.sources}
    limits = {x["limit_id"] for x in records["ad_limits"] if (x["ad_id"], x["scope_id"]) in pairs}
    tests = {t["comparison_id"] for t in records["ab_tests"] if t["delivery_id"] in sources}
    return {a for a, _ in pairs} | {s for _, s in pairs} | sources | limits | tests


def score(events: list[dict[str, Any]], facts: Facts) -> dict[str, Any]:
    read = ids_read(events, facts.known)
    sent_back = sum(e.get("stage") == "sent_back" for e in events)
    given_up = any(e.get("stage") == "not_decided" for e in events)
    unread = facts.cited - read
    parts = {
        "retrieval": len(facts.needed & read) / len(facts.needed) if facts.needed else 1.0,
        "checked": float(checked(events)),
        "citations": 1 - len(unread) / len(facts.cited) if facts.cited else 1.0,
        "first_time": 1.0 if not sent_back else REPAIRED,
    }
    total = sum(WEIGHTS[k] * v for k, v in parts.items())
    return {
        "score": 0.0 if given_up else total,
        "parts": parts,
        "tool_calls": sum(e.get("kind") == "tool" for e in events),
        "repair_turns": sent_back,
        "not_decided": given_up,
        "unread_citations": sorted(unread),
    }
