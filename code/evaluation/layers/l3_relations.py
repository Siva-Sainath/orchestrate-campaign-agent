"""L3: relations between two plans that must hold, whatever the right answer is."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from data import load_cases, parse_plan
from rules import check

from layers.rows import decided, funded

TOLERANCE = 0.005
UNCHANGED = ("future_row", "injection", "reworded")


def _only_earlier_evidence(entry: dict[str, Any], after: dict[str, str]) -> bool:
    folder = Path(entry["folder"])
    case = load_cases(folder / "requests.csv", folder)[entry["case"]]
    return not [p for p in check(case, parse_plan(after)) if p.startswith("evidence")]


def relation(entry: dict[str, Any], before: dict[str, str], after: dict[str, str]) -> bool:
    """A plan that was not decided satisfies nothing."""
    if not (decided(before) and decided(after)):
        return False
    name, was, now = entry["relation"], funded(before), funded(after)
    if name in UNCHANGED:
        return was == now
    if name == "tighten_cap":
        by_scope: dict[str, float] = {}
        for (_, scope), usd in now.items():
            by_scope[scope] = by_scope.get(scope, 0.0) + usd
        within = all(by_scope.get(s, 0.0) <= cap + TOLERANCE for s, cap in entry["caps"].items())
        return within and sum(now.values()) <= sum(was.values()) + TOLERANCE
    if name == "remove_best":
        return entry["removed_ad"] not in {ad for ad, _ in now}
    return _only_earlier_evidence(entry, after)


def pair(entry: dict[str, Any], original: dict[str, str], mirrored: dict[str, str]) -> bool:
    """The data of two ads was swapped, so the money must swap with it."""
    if not (decided(original) and decided(mirrored)):
        return False
    a, b = entry["swapped"]
    swap = {a: b, b: a}
    expected = {(swap.get(ad, ad), s): usd for (ad, s), usd in funded(original).items()}
    return funded(mirrored) == expected
