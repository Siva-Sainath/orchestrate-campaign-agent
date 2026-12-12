"""Fill the best options first without passing any cap."""

from __future__ import annotations

from dataclasses import dataclass, field

from rules import Case, current_limit


@dataclass(frozen=True)
class Allocation:
    ad: str
    scope: str
    cents: int


@dataclass(frozen=True)
class Booking:
    """All-or-nothing prices, and how many placements may be bought."""

    whole: dict[tuple[str, str], int] = field(default_factory=dict)
    limit: int | None = None


def allocate(
    case: Case, ranked: list[tuple[str, str]], booking: Booking | None = None
) -> list[Allocation]:
    booking = booking or Booking()
    remaining = case.budget_cents
    used: dict[str, int] = {}
    chosen: list[Allocation] = []
    for ad, scope_id in ranked:
        scope = case.scopes.get(scope_id)
        if scope is None or not scope.eligible or ad not in case.ads:
            continue
        room = [remaining]
        if scope.cap_cents is not None:
            room.append(scope.cap_cents - used.get(scope_id, 0))
        limit = current_limit(scope.limits.get(ad, ()), case.as_of)
        if limit:
            room.append(0 if limit.remaining_capacity == 0 else limit.max_cents)
        cents = min(room)
        price = booking.whole.get((ad, scope_id))
        if price is not None:
            cents = price if cents >= price else 0
        if booking.limit is not None and len(chosen) >= booking.limit:
            break
        if cents <= 0 or any(a.ad == ad and a.scope == scope_id for a in chosen):
            continue
        chosen.append(Allocation(ad, scope_id, cents))
        used[scope_id] = used.get(scope_id, 0) + cents
        remaining -= cents
    return chosen
