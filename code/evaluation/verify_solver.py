"""Exhaustive checks on the allocator, and proof that the score can tell plans apart.

PYTHONPATH=evaluation:solver python3 evaluation/verify_solver.py
"""

from __future__ import annotations

import json
import sys
import types
from collections.abc import Iterator
from itertools import permutations, product
from pathlib import Path
from typing import Any

import allocate as real_allocator
from bench import WEIGHTS, Row, score_all, total
from data import DATASET, read_csv
from rules import Case, Limit, Plan, Scope, check

SOURCE_PATH = real_allocator.__file__ or ""
PAIRS = (("a", "s1"), ("b", "s1"), ("a", "s2"), ("peer", "s2"))
EMPTY_CEILING = 30
BUDGETS = (0, 5000, 10000)
CAPS = (None, 4000, 12000)
LIMITS: tuple[tuple[Limit, ...], ...] = (
    (),
    (Limit(3000, None, "2026-01-01", "2026-01-01"),),
    (Limit(9000, 0, "2026-01-01", "2026-01-01"),),
)

BREAKS = {
    "scope cap ignored": ("room.append(scope.cap_cents - used.get(scope_id, 0))", "pass"),
    "split spend not counted": (" - used.get(scope_id, 0)", ""),
    "ad limit ignored": ("limit.max_cents", "10**9"),
    "empty capacity funded": ("0 if limit.remaining_capacity == 0 else", ""),
    "ineligible scope funded": (" or not scope.eligible", ""),
    "peer ad funded": (" or ad not in case.ads", ""),
    "budget not reduced": ("remaining -= cents", "pass"),
    "stops after one": ("remaining -= cents", "remaining = 0"),
}


def worlds() -> Iterator[Case]:
    for budget, cap, eligible, la, lb in product(BUDGETS, CAPS, (True, False), LIMITS, LIMITS):
        scopes = {
            "s1": Scope(True, cap, {"a": la, "b": lb}),
            "s2": Scope(eligible, cap, {"a": lb}),
        }
        yield Case(budget, "2026-06-01", scopes, frozenset({"a", "b"}), {})


def room_left(case: Case, chosen: list[Any], pair: tuple[str, str]) -> int:
    """How much more this pair could legally take, worked out apart from the allocator."""
    ad, scope_id = pair
    scope = case.scopes[scope_id]
    if not scope.eligible or ad not in case.ads:
        return 0
    if any(a.ad == ad and a.scope == scope_id for a in chosen):
        return 0
    room: int = case.budget_cents - sum(a.cents for a in chosen)
    if scope.cap_cents is not None:
        room = min(room, scope.cap_cents - sum(a.cents for a in chosen if a.scope == scope_id))
    for limit in scope.limits.get(ad, ()):
        room = min(room, 0 if limit.remaining_capacity == 0 else limit.max_cents)
    return room


def first_failure(allocator: Any) -> tuple[int, str | None]:
    count = 0
    for case in worlds():
        for ranked in permutations(PAIRS):
            count += 1
            chosen = allocator(case, list(ranked))
            spent = sum(a.cents for a in chosen)
            plan = Plan(tuple((a.ad, a.scope, a.cents) for a in chosen), case.budget_cents - spent)
            problems = check(case, plan)
            problems += [
                f"money left that {pair} could take"
                for pair in ranked
                if room_left(case, chosen, pair) > 0
            ]
            if problems:
                return count, f"{problems} for {case} ranked {ranked}"
    return count, None


def mutant(source: str) -> Any:
    module = types.ModuleType("mutant_allocate")
    sys.modules[module.__name__] = module
    exec(compile(source, module.__name__, "exec"), module.__dict__)
    return module.allocate


def _overspend(row: Row) -> Row:
    allocations = json.loads(row["allocations_json"])
    for a in allocations:
        a["allocation_usd"] += 1
    return {**row, "allocations_json": json.dumps(allocations)}


def _nothing(row: Row) -> Row:
    emptied = ("allocations", "decision_metrics", "comparisons", "evidence_refs")
    return {**row, **{f"{name}_json": "[]" for name in emptied}, "unallocated_budget_usd": "0"}


def _mean(plans: dict[str, Row]) -> float:
    everything = score_all(plans)
    return sum(total(everything[c]) for c in plans) / len(plans)


def scorer_problems() -> list[str]:
    """Only samples that fund something, so every tampered plan really differs."""
    gold = {
        c: r
        for c, r in read_csv(DATASET / "sample_output.csv").items()
        if r["allocations_json"] != "[]"
    }
    perfect = _mean(gold)
    empty = _mean({c: _nothing(r) for c, r in gold.items()})
    greedy = _mean({c: _overspend(r) for c, r in gold.items()})
    print(f"scorer anchors: gold={perfect:.1f} empty={empty:.1f} overspend={greedy:.1f}")
    found = []
    if round(perfect, 6) != sum(WEIGHTS.values()):
        found.append("the worked answers do not score 100")
    if empty > EMPTY_CEILING:
        found.append("doing nothing scores too high")
    if greedy > empty:
        found.append("breaking the budget beats doing nothing")
    return found


def main() -> int:
    source = Path(SOURCE_PATH).read_text(encoding="utf-8")
    count, problem = first_failure(real_allocator.allocate)
    if problem:
        print(f"FAIL allocator after {count} worlds\n{problem}")
        return 1
    print(f"allocator: legal and leaves no usable money in all {count} small worlds")
    missed = []
    for name, (old, new) in BREAKS.items():
        if source.count(old) != 1:
            missed.append(f"{name} (stale: update BREAKS)")
        elif first_failure(mutant(source.replace(old, new)))[1] is None:
            missed.append(name)
    print(f"deliberate breaks caught: {len(BREAKS) - len(missed)}/{len(BREAKS)}")
    problems = [f"missed break: {m}" for m in missed] + scorer_problems()
    for line in problems:
        print(" ", line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
