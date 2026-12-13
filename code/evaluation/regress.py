"""Regression gate: a new 500-request run must be no worse than the previous one. No model call.

python3 evaluation/regress.py NEW.csv OLD.csv [--samples NEW_SAMPLES.csv]

Exit 0 when every gate holds, 1 when any gate is worse. Changed rows are listed for review.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "core")]

from audit import problems_in  # noqa: E402
from data import DATASET  # noqa: E402
from picture_labels import score as picture_score  # noqa: E402

TEMPLATE = DATASET / "output.csv"
REQUESTS = DATASET / "marketing_requests.csv"
SAMPLE_REQUESTS = DATASET / "sample_marketing_requests.csv"
SAMPLE_ANSWERS = DATASET / "sample_output.csv"
CENT = 1e-6


def read(path: Path) -> list[dict[str, str]]:
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def keys(rows: list[dict[str, str]]) -> dict[str, set[str]]:
    """Every JSON key path per column, so a new or renamed field is caught."""
    found: dict[str, set[str]] = {}

    def walk(column: str, node: Any, prefix: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                found.setdefault(column, set()).add(prefix + k)
                walk(column, v, prefix + k + ".")
        elif isinstance(node, list):
            for item in node:
                walk(column, item, prefix)

    for row in rows:
        for column, cell in row.items():
            if column.endswith("_json"):
                walk(column, json.loads(cell), "")
    return found


def contract(path: Path, requests: Path) -> list[str]:
    """Format problems: header, order, arrays, whole dollars that add up, known keys only."""
    problems = []
    with path.open(newline="", encoding="utf-8") as handle:
        header = next(csv.reader(handle))
    with TEMPLATE.open(newline="", encoding="utf-8") as handle:
        if header != next(csv.reader(handle)):
            problems.append("header differs from dataset/output.csv")
    rows, asks = read(path), read(requests)
    if [r["case_id"] for r in rows] != [a["case_id"] for a in asks]:
        problems.append("rows are not one per request in request order")
    budget = {a["case_id"]: float(a["budget_usd"]) for a in asks}
    for row in rows:
        cells = {c: json.loads(v) for c, v in row.items() if c.endswith("_json")}
        if any(not isinstance(v, list) for v in cells.values()):
            problems.append(f"{row['case_id']}: a _json cell is not an array")
        amounts = [float(a["allocation_usd"]) for a in cells["allocations_json"]]
        left = float(row["unallocated_budget_usd"])
        if any(x != int(x) for x in [*amounts, left]):
            problems.append(f"{row['case_id']}: not whole dollars")
        if abs(sum(amounts) + left - budget.get(row["case_id"], -1)) > CENT:
            problems.append(f"{row['case_id']}: allocations plus unallocated differ from budget")
        if not row["rationale"].strip():
            problems.append(f"{row['case_id']}: empty rationale")
    allowed = keys(read(SAMPLE_ANSWERS))
    for column, seen in keys(rows).items():
        extra = seen - allowed.get(column, set())
        if extra:
            problems.append(f"{column}: keys not in sample_output.csv: {sorted(extra)}")
    return problems


def plan_key(row: dict[str, str]) -> tuple[Any, ...]:
    lines = json.loads(row["allocations_json"])
    funded = sorted(
        (x["ad_variant_id"], x["scope"]["scope_id"], round(float(x["allocation_usd"])))
        for x in lines
    )
    return (tuple(funded), round(float(row["unallocated_budget_usd"])))


def sample_exact(path: Path) -> tuple[int, int, list[str]]:
    want = {r["case_id"]: r for r in read(SAMPLE_ANSWERS)}
    got = {r["case_id"]: r for r in read(path)}
    misses = [c for c in want if c not in got or plan_key(got[c]) != plan_key(want[c])]
    return len(want) - len(misses), len(want), misses


def gates(new: Path, old: Path, samples: Path | None) -> tuple[list[str], list[str]]:
    """(failures, notes). A failure means the new run is worse on that gate."""
    failures: list[str] = [f"contract: {p}" for p in contract(new, REQUESTS)[:20]]
    notes: list[str] = []
    new_breaks = {c for c, p in problems_in(read_map(new), REQUESTS).items() if p}
    old_breaks = {c for c, p in problems_in(read_map(old), REQUESTS).items() if p}
    notes.append(f"money-rule breaks: new {len(new_breaks)}, old {len(old_breaks)}")
    if new_breaks:
        failures.append(f"money-rule breaks in {sorted(new_breaks)[:10]}")
    pic_new, pic_old = picture_score(new), picture_score(old)
    notes.append(f"picture labels: new {pic_new}, old {pic_old}")
    if pic_new["blocked_funded"] > pic_old["blocked_funded"]:
        failures.append("picture labels: more blocked ads funded than before")
    if pic_new["fundable_funded"] < pic_old["fundable_funded"]:
        failures.append("picture labels: fewer fundable ads funded than before")
    if samples is not None:
        exact, total, misses = sample_exact(samples)
        notes.append(f"samples dollar-exact: {exact}/{total}")
        if misses:
            failures.append(f"samples not dollar-exact: {misses}")
        failures += [f"samples contract: {p}" for p in contract(samples, SAMPLE_REQUESTS)[:10]]
    a, b = read_map(new), read_map(old)
    changed = sorted(c for c in a if c in b and plan_key(a[c]) != plan_key(b[c]))
    empty_new = sum(json.loads(r["allocations_json"]) == [] for r in a.values())
    empty_old = sum(json.loads(r["allocations_json"]) == [] for r in b.values())
    notes.append(f"rows funding nothing: new {empty_new}, old {empty_old}")
    notes.append(f"rows whose allocation changed: {len(changed)}: {changed}")
    return failures, notes


def read_map(path: Path) -> dict[str, dict[str, str]]:
    return {r["case_id"]: r for r in read(path)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("new", type=Path)
    parser.add_argument("old", type=Path)
    parser.add_argument("--samples", type=Path)
    args = parser.parse_args()
    failures, notes = gates(args.new, args.old, args.samples)
    for line in notes:
        print(line)
    for line in failures:
        print("WORSE:", line)
    print("REGRESSION GATE:", "FAIL" if failures else "PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
