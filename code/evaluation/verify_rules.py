"""Bounded exhaustive check of rules.check, plus proof that the check can fail.

Evidence tool for the interview and the project report: not used to produce output.csv.

Every small world is built and rules.check must accept exactly what SPEC accepts.
Then the checker is broken on purpose and each broken copy must be caught.
Covers each rule group exhaustively; combinations across groups are not covered.
"""

from __future__ import annotations

import itertools
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

SOURCE = (Path(__file__).resolve().parents[1] / "core" / "rules.py").read_text()
EARLY, MID, NOW, LATE = "2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"


def money_worlds(r: Any) -> Iterator[tuple[Any, Any, bool]]:
    scopes = {s: r.Scope(True, None) for s in ("s1", "s2")}
    amounts = range(-1, 4)
    for budget, left in itertools.product(range(5), range(-2, 6)):
        case = r.Case(budget, NOW, scopes, frozenset({"a"}), {})
        for n in range(3):
            for spend in itertools.product(amounts, repeat=n):
                allocs = tuple(("a", s, c) for s, c in zip(("s1", "s2"), spend, strict=False))
                ok = sum(spend) + left == budget and left >= 0 and all(c > 0 for c in spend)
                yield case, r.Plan(allocs, left), ok


def placement_worlds(r: Any) -> Iterator[tuple[Any, Any, bool]]:
    newer: list[Any] = [None]
    dates = ((MID, MID), (MID, LATE), (LATE, MID), (LATE, LATE))
    newer += list(itertools.product((0, 2, 4), (None, 0, 3), dates))
    for eligible, cap, new in itertools.product((True, False), (None, 1, 3), newer):
        limits = [r.Limit(2, None, EARLY, EARLY)]
        if new:
            limits.append(r.Limit(new[0], new[1], *new[2]))
        scope = r.Scope(eligible, cap, {"a": tuple(limits)})
        case = r.Case(9, NOW, {"s1": scope}, frozenset({"a", "b"}), {})
        for ad, where, first, second in itertools.product(
            ("a", "b", "peer"), ("s1", "other"), range(1, 5), range(3)
        ):
            allocs = [(ad, where, first)] + ([(ad, where, second)] if second else [])
            total = first + second
            ok = ad in ("a", "b") and where == "s1" and eligible
            ok = ok and (cap is None or total <= cap)
            if ad == "a":
                shown = new if new and max(new[2]) <= NOW else (2, None, EARLY)
                ok = ok and total <= shown[0] and shown[1] != 0
            yield case, r.Plan(tuple(allocs), 9 - total), ok


def evidence_worlds(r: Any) -> Iterator[tuple[Any, Any, bool]]:
    dates = {"old": EARLY, "today": NOW, "future": LATE, "timeless": None}
    case = r.Case(1, NOW, {"s1": r.Scope(True, None)}, frozenset({"a"}), dates)
    for source, funded, value, op, meets in itertools.product(
        (None, "old", "today", "future", "timeless", "made_up"),
        (True, False),
        (None, 5.0, 10.0, 15.0),
        ("<=", ">="),
        (True, False, None),
    ):
        allocs = (("a", "s1", 1),) if funded else ()
        metric = r.Metric("a", "s1", value, op, 10.0, meets)
        plan = r.Plan(allocs, 1 - len(allocs), (metric,), (source,) if source else ())
        truth = None if value is None else (value <= 10 if op == "<=" else value >= 10)
        ok = source not in ("future", "made_up")
        ok = ok and (meets is None or meets == truth) and not (funded and meets is False)
        yield case, plan, ok


def load(source: str) -> Any:
    module = types.ModuleType("rules_under_test")
    sys.modules[module.__name__] = module
    exec(compile(source, "rules.py", "exec"), module.__dict__)
    return module


def first_disagreement(source: str) -> tuple[int, str | None]:
    r = load(source)
    count = 0
    for worlds in (money_worlds, placement_worlds, evidence_worlds):
        for case, plan, ok in worlds(r):
            count += 1
            if (not r.check(case, plan)) != ok:
                return count, f"{worlds.__name__}: spec says {ok} for {plan} / {case}"
    return count, None


BREAKS = {
    "budget need not add up": ("!= case.budget_cents", "> 10**9"),
    "negative leftover": ("plan.unallocated_cents < 0", "False"),
    "zero allocation": ("cents <= 0", "cents < 0"),
    "peer ads fundable": ("if ad not in case.ads:", "if False:"),
    "ineligible scope": ("or not scope.eligible", ""),
    "placement cap ignored": ("cents > scope.cap_cents", "False"),
    "split spend hides cap": ("by_scope[where] += cents", "by_scope[where] = cents"),
    "ad limit ignored": ("cents > limit.max_cents", "False"),
    "cap not yet in force applied": (" and x.effective_on <= as_of", ""),
    "future limit used": ("x.reported_on <= as_of", "True"),
    "oldest limit used": ("return max(", "return min("),
    "empty capacity funded": ("limit.remaining_capacity == 0", "False"),
    "invented evidence": ("source not in case.source_dates:", "False:"),
    "future evidence": ("published > case.as_of", "False"),
    "wrong verdict stated": ("m.meets != expected", "False"),
    "failing ad funded": ("in funded and m.meets is False", "in funded and False"),
}


def main() -> int:
    count, problem = first_disagreement(SOURCE)
    if problem:
        print(f"FAIL after {count} worlds\n{problem}")
        return 1
    print(f"rules agree with the spec in all {count} small worlds")
    missed = []
    for name, (old, new) in BREAKS.items():
        if SOURCE.count(old) != 1:
            missed.append(f"{name} (stale: update BREAKS)")
            continue
        try:
            caught = first_disagreement(SOURCE.replace(old, new))[1] is not None
        except (KeyError, IndexError, TypeError):
            caught = True
        if not caught:
            missed.append(name)
    print(f"deliberate breaks caught: {len(BREAKS) - len(missed)}/{len(BREAKS)}")
    for name in missed:
        print("  missed:", name)
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
