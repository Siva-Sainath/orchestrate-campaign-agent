"""Split a budget in whole dollars. No model, no records: options and limits in, dollars out."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

Key = tuple[str, str]
# Small enough never to outweigh a real difference; it only orders equal options.
TIE = 1e-9  # picked by hand: below any real difference


@dataclass(frozen=True)
class Option:
    """A placement money may go to. gain is the goal value of one dollar there."""

    key: Key
    gain: float
    cap: int | None = None
    block: int | None = None


@dataclass(frozen=True)
class Group:
    """A limit shared by several placements: total dollars, or how many may be bought."""

    members: frozenset[Key]
    dollars: int | None = None
    count: int | None = None


class _Model:
    """Variables: dollars for each option, then a bought-or-not flag for each."""

    def __init__(self, options: list[Option], budget: int) -> None:
        self.n = len(options)
        self.most = [o.block or (budget if o.cap is None else min(o.cap, budget)) for o in options]
        self.rows: list[np.ndarray] = []
        self.low: list[float] = []
        self.high: list[float] = []

    def row(self, values: dict[int, float], low: float, high: float) -> None:
        line = np.zeros(2 * self.n)
        line[list(values)] = list(values.values())
        self.rows.append(line)
        self.low.append(low)
        self.high.append(high)

    def add_option(self, i: int, option: Option) -> None:
        flag = self.n + i
        if option.block is None:
            self.row({i: 1, flag: -self.most[i]}, -np.inf, 0)
            self.row({i: -1, flag: 1}, -np.inf, 0)
        else:
            self.row({i: 1, flag: -option.block}, 0, 0)
            if option.cap is not None and option.block > option.cap:
                self.row({flag: 1}, 0, 0)


def solve(options: list[Option], groups: list[Group], budget: int) -> dict[Key, int]:
    """The split with the most total gain. Options are given in order of preference on ties."""
    useful = [o for o in options if o.gain > 0]
    if not useful or budget <= 0:
        return {}
    model = _Model(useful, budget)
    n = model.n
    for i, option in enumerate(useful):
        model.add_option(i, option)
    model.row(dict.fromkeys(range(n), 1), 0, budget)
    blocks = {n + i: 1.0 for i, o in enumerate(useful) if o.block is not None}
    if blocks:
        model.row(blocks, 0, 1)
    for group in groups:
        mine = [i for i, o in enumerate(useful) if o.key in group.members]
        if mine and group.dollars is not None:
            model.row(dict.fromkeys(mine, 1), 0, group.dollars)
        if mine and group.count is not None:
            model.row({n + i: 1 for i in mine}, 0, group.count)
    worth = [o.gain + TIE * (n - i) for i, o in enumerate(useful)] + [0.0] * n
    result = milp(
        c=-np.array(worth),
        constraints=LinearConstraint(np.array(model.rows), model.low, model.high),
        integrality=np.ones(2 * n, dtype=np.int64),
        bounds=Bounds(0, np.array([*model.most, *[1] * n])),
    )
    if not result.success:
        raise RuntimeError(f"solver failed: {result.message}")
    dollars = np.rint(result.x[:n]).astype(int)
    return {o.key: int(d) for o, d in zip(useful, dollars, strict=True) if d > 0}
