"""Hard rules a campaign plan must obey. Pure functions, money in integer cents."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Limit:
    max_cents: int
    remaining_capacity: int | None
    reported_on: str
    effective_on: str


@dataclass(frozen=True)
class Scope:
    eligible: bool
    cap_cents: int | None
    limits: dict[str, tuple[Limit, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Case:
    budget_cents: int
    as_of: str
    scopes: dict[str, Scope]
    ads: frozenset[str]
    source_dates: dict[str, str | None]


@dataclass(frozen=True)
class Metric:
    ad: str
    scope: str
    value: float | None
    operator: str
    limit: float
    meets: bool | None


@dataclass(frozen=True)
class Plan:
    allocations: tuple[tuple[str, str, int], ...]
    unallocated_cents: int
    metrics: tuple[Metric, ...] = ()
    sources: tuple[str, ...] = ()


def current_limit(limits: tuple[Limit, ...], as_of: str) -> Limit | None:
    """The newest limit both published and already in force on the decision date."""
    visible = [x for x in limits if x.reported_on <= as_of and x.effective_on <= as_of]
    if not visible:
        return None
    return max(
        visible,
        key=lambda x: (x.reported_on, x.effective_on, x.remaining_capacity == 0, -x.max_cents),
    )


def _money(case: Case, plan: Plan) -> list[str]:
    found = []
    spent = sum(cents for _, _, cents in plan.allocations)
    if spent + plan.unallocated_cents != case.budget_cents:
        found.append("budget: spend plus unallocated differs from budget")
    if plan.unallocated_cents < 0:
        found.append("budget: unallocated is negative")
    if any(cents <= 0 for _, _, cents in plan.allocations):
        found.append("budget: allocation is not positive")
    return found


def _placements(case: Case, plan: Plan) -> list[str]:
    found = []
    by_scope: dict[str, int] = defaultdict(int)
    by_pair: dict[tuple[str, str], int] = defaultdict(int)
    for ad, where, cents in plan.allocations:
        by_scope[where] += cents
        by_pair[ad, where] += cents
        if ad not in case.ads:
            found.append(f"ad: {ad} is not a client ad for this campaign")
    for scope_id, cents in by_scope.items():
        scope = case.scopes.get(scope_id)
        if scope is None or not scope.eligible:
            found.append(f"scope: {scope_id} is not eligible for this case")
        elif scope.cap_cents is not None and cents > scope.cap_cents:
            found.append(f"cap: {scope_id} is over its placement cap")
    for (ad, scope_id), cents in by_pair.items():
        scope = case.scopes.get(scope_id)
        limit = current_limit(scope.limits.get(ad, ()), case.as_of) if scope else None
        if limit is None:
            continue
        if cents > limit.max_cents:
            found.append(f"cap: {ad} in {scope_id} is over its ad limit")
        if limit.remaining_capacity == 0:
            found.append(f"capacity: {ad} in {scope_id} has none left")
    return found


def _evidence(case: Case, plan: Plan) -> list[str]:
    found = []
    for source in plan.sources:
        if source not in case.source_dates:
            found.append(f"evidence: {source} does not exist")
            continue
        published = case.source_dates[source]
        if published is not None and published > case.as_of:
            found.append(f"evidence: {source} was published after as_of")
    funded = {(ad, scope) for ad, scope, _ in plan.allocations}
    for m in plan.metrics:
        expected = None
        if m.value is not None:
            expected = m.value <= m.limit if m.operator == "<=" else m.value >= m.limit
        if m.meets is not None and m.meets != expected:
            found.append(f"limit: {m.ad} in {m.scope} states the wrong verdict")
        if (m.ad, m.scope) in funded and m.meets is False:
            found.append(f"limit: funded {m.ad} in {m.scope} fails the second limit")
    return found


def check(case: Case, plan: Plan) -> list[str]:
    """Every broken rule, or an empty list."""
    return _money(case, plan) + _placements(case, plan) + _evidence(case, plan)
