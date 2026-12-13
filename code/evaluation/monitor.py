"""Fit monitor: is a design getting better on the tuning cases only?

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/monitor.py ARCH     reads synthetic_data/eval/ARCH_{T,S,M,H}.summary.json
"""

from __future__ import annotations

import datetime
import json
import sys
from datetime import UTC
from pathlib import Path

from data import ROOT
from dotenv import load_dotenv
from observe import flush, score

EVAL = ROOT / "synthetic_data" / "eval"
Summary = dict[str, float | None]
GAPS = {
    "T_minus_H_l1": ("T_l1", "H_l1"),
    "T_minus_S_l2": ("T_l2", "S_l2"),
    "T_minus_S_l3": ("T_l3", "S_l3"),
}


def gaps(now: Summary) -> dict[str, float]:
    return {
        name: round(a - b, 4)
        for name, (x, y) in GAPS.items()
        if (a := now.get(x)) is not None and (b := now.get(y)) is not None
    }


def _rose(before: Summary, after: Summary, key: str) -> bool:
    a, b = before.get(key), after.get(key)
    return a is not None and b is not None and b > a


def overfit(before: Summary | None, after: Summary) -> bool:
    """Flag when the tuning score rises while the stress or metamorphic score falls."""
    if before is None:
        return False
    tuned = _rose(before, after, "T_l1") or _rose(before, after, "T_l2")
    fell = any(_rose(after, before, key) for key in ("S_l2", "S_l3", "M_pass"))
    return tuned and fell


def current(arch: str, folder: Path) -> Summary:
    keys = {"T": ("l1", "l2", "l3"), "H": ("l1",), "S": ("l2", "l3"), "M": ()}
    found: Summary = {}
    for name, layers in keys.items():
        path = folder / f"{arch}_{name}.summary.json"
        means = json.loads(path.read_text()) if path.exists() else {}
        for layer in layers:
            found[f"{name}_{layer}"] = means.get(layer)
        if name == "M":
            found["M_pass"] = means.get("pass_rate")
    return found


def main() -> int:
    load_dotenv(ROOT / "code" / ".env")
    arch = sys.argv[1]
    history = EVAL / f"monitor_{arch}.jsonl"
    past = history.read_text().splitlines() if history.exists() else []
    now = current(arch, EVAL)
    flag = overfit(json.loads(past[-1])["now"] if past else None, now)
    row = {
        "at": datetime.datetime.now(tz=UTC).isoformat(timespec="seconds"),
        "now": now,
        "gaps": gaps(now),
        "overfit": flag,
    }
    EVAL.mkdir(parents=True, exist_ok=True)
    with history.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
    for name, value in {**gaps(now), "overfit_flag": float(flag)}.items():
        score(f"monitor:{arch}", name, value)
    flush()
    print(json.dumps(row))
    return 0


if __name__ == "__main__":
    sys.exit(main())
