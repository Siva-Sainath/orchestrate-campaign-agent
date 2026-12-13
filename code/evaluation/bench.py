"""One score out of 100 for any set of plans, against the worked samples.

Evidence tool for the interview and the project report: not used to produce output.csv.

  python3 evaluation/bench.py PLANS.csv [--holdout "reason"]

Creative advice and the written rationale are not scored yet.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from datetime import UTC
from pathlib import Path
from typing import Any

from data import DATASET, load_cases, parse_plan, read_csv
from rules import Case, check
from score import diagnose, held_out

from main import record_peek

WEIGHTS = {"funding": 50, "metrics": 25, "evidence": 10, "comparisons": 10, "unallocated": 5}
TOLERANCE = 0.011
BOARD = Path(__file__).with_name("leaderboard.tsv")
Row = dict[str, str]


def f1(got: set[Any], want: set[Any]) -> float:
    if not got and not want:
        return 1.0
    return 2 * len(got & want) / (len(got) + len(want))


def _funded(row: Row) -> dict[tuple[str, str], float]:
    return {
        (a["ad_variant_id"], a["scope"]["scope_id"]): float(a["allocation_usd"])
        for a in json.loads(row["allocations_json"])
    }


def funding(got: Row, want: Row) -> float:
    mine, gold = _funded(got), _funded(want)
    gap = sum(abs(mine.get(k, 0) - gold.get(k, 0)) for k in mine.keys() | gold.keys())
    total = sum(mine.values()) + sum(gold.values())
    closeness = 1.0 if not total else 1 - gap / total
    return (f1(set(mine), set(gold)) + closeness) / 2


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= TOLERANCE


def _by_pair(row: Row) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (m["ad_variant_id"], m["scope"]["scope_id"]): m
        for m in json.loads(row["decision_metrics_json"])
    }


def metrics(got: Row, want: Row) -> float:
    mine, gold = _by_pair(got), _by_pair(want)
    if not gold:
        return 1.0
    total = 0.0
    for key, expected in gold.items():
        if key not in mine:
            continue
        a, b = mine[key], expected
        total += (
            sum(
                (
                    _close(a["primary"]["value"], b["primary"]["value"]),
                    a["primary"]["status"] == b["primary"]["status"],
                    _close(a["secondary"]["value"], b["secondary"]["value"]),
                    a["secondary"]["meets_limit"] == b["secondary"]["meets_limit"],
                )
            )
            / 4
        )
    return total / len(gold)


def _ids(row: Row, column: str, key: str) -> set[str]:
    return {item[key] for item in json.loads(row[column]) if item.get(key)}


def parts(got: Row, want: Row) -> dict[str, float]:
    return {
        "funding": funding(got, want),
        "metrics": metrics(got, want),
        "evidence": f1(
            _ids(got, "evidence_refs_json", "source_id"),
            _ids(want, "evidence_refs_json", "source_id"),
        ),
        "comparisons": f1(
            _ids(got, "comparisons_json", "comparison_id"),
            _ids(want, "comparisons_json", "comparison_id"),
        ),
        "unallocated": float(
            float(got["unallocated_budget_usd"]) == float(want["unallocated_budget_usd"])
        ),
    }


def score_case(case: Case, got: Row, want: Row) -> dict[str, float]:
    """A plan that breaks a hard rule scores zero on everything."""
    if check(case, parse_plan(got)):
        return dict.fromkeys(WEIGHTS, 0.0)
    return parts(got, want)


def total(marks: dict[str, float]) -> float:
    return sum(WEIGHTS[name] * value for name, value in marks.items())


def score_all(plans: dict[str, Row]) -> dict[str, dict[str, float]]:
    want = read_csv(DATASET / "sample_output.csv")
    cases = load_cases(DATASET / "sample_marketing_requests.csv")
    empty = dict.fromkeys(WEIGHTS, 0.0)
    return {
        c: score_case(cases[c], plans[c], row) if c in plans else empty for c, row in want.items()
    }


def report(label: str, marks: list[dict[str, float]]) -> float:
    mean = sum(total(m) for m in marks) / len(marks)
    detail = " ".join(f"{n}={sum(m[n] for m in marks) / len(marks):.0%}" for n in WEIGHTS)
    print(f"{label:5} score {mean:5.1f}/100 over {len(marks)} cases | {detail}")
    return mean


def record_run(label: str, marks: list[dict[str, float]]) -> None:
    """One line per configuration, so architectures can be compared later."""
    row = [
        datetime.datetime.now(tz=UTC).isoformat(timespec="seconds"),
        label,
        f"{sum(map(total, marks)) / len(marks):.1f}",
        str(sum(total(m) == 0 for m in marks)),
        *(f"{sum(m[n] for m in marks) / len(marks):.2f}" for n in WEIGHTS),
    ]
    if not BOARD.exists():
        header = ["at", "config", "dev_score", "zeroed_cases", *WEIGHTS]
        BOARD.write_text("\t".join(header) + "\n", encoding="utf-8")
    with BOARD.open("a", encoding="utf-8") as handle:
        handle.write("\t".join(row) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("plans", type=Path)
    parser.add_argument("--holdout", metavar="REASON")
    parser.add_argument("--label", help="record this run on the leaderboard")
    args = parser.parse_args()
    marks = score_all(read_csv(args.plans))
    hidden = held_out(read_csv(DATASET / "sample_output.csv"))
    dev = {c: m for c, m in marks.items() if c not in hidden}
    dev_mean = report("dev", list(dev.values()))
    worst = sorted(dev, key=lambda c: total(dev[c]))[:8]
    print("weakest:", " ".join(f"{c}:{total(dev[c]):.0f}" for c in worst))
    if args.label:
        record_run(args.label, list(dev.values()))
    if args.holdout:
        held = report("held", [marks[c] for c in sorted(hidden)])
        record_peek(args.holdout, round(held, 1))
        print(diagnose((round(dev_mean), 100), (round(held), 100)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
