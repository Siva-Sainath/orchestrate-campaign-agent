"""Numbers for docs/run2_vs_run1.md, all counted from files.

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/compare_runs.py RUN1.csv RUN2.csv RUN2.trace.jsonl \
    [--samples SAMPLES.csv SAMPLES.trace.jsonl]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "core")]

from data import DATASET  # noqa: E402


def load(path: Path) -> dict[str, dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return {r["case_id"]: r for r in csv.DictReader(handle)}


def money(row: dict[str, str]) -> tuple[tuple[Any, ...], float]:
    lines = sorted(
        (a["ad_variant_id"], a["scope"]["scope_id"], a["allocation_usd"])
        for a in json.loads(row["allocations_json"])
    )
    return tuple(lines), float(row["unallocated_budget_usd"])


def drafts(trace: Path) -> dict[str, dict[int, tuple[tuple[Any, ...], float]]]:
    """Dollars of each round's draft, rebuilt from the tool calls in the trace."""
    allocs: dict[tuple[str, str], tuple[tuple[Any, ...], float]] = {}
    last: dict[str, str] = {}
    found: dict[str, dict[int, tuple[tuple[Any, ...], float]]] = defaultdict(dict)
    with trace.open(encoding="utf-8") as handle:
        for line in handle:
            r = json.loads(line)
            case = r.get("case")
            if r.get("stage") == "tool" and r["tool"] == "plan_allocation":
                out = json.loads(r["output"])
                if "allocation_id" in out:
                    lines = tuple(
                        sorted(
                            (x["ad_id"], x["scope_id"], x["allocation_usd"]) for x in out["lines"]
                        )
                    )
                    allocs[case, out["allocation_id"]] = (lines, float(out["unallocated_usd"]))
            elif r.get("stage") == "tool" and r["tool"] == "submit_plan":
                if "received" in r["output"]:
                    last[case] = json.loads(r["args"])["allocation_id"]
            elif r.get("stage") == "review" and case in last:
                found[case][r["turn"]] = allocs.get((case, last[case]), ((), 0.0))
    return found


def loop_gain(trace: Path) -> dict[str, Any]:
    want = {c: money(r) for c, r in load(DATASET / "sample_output.csv").items()}
    by_turn = drafts(trace)
    kept: dict[str, int] = {}
    findings: dict[str, dict[int, list[dict[str, Any]]]] = defaultdict(dict)
    with trace.open(encoding="utf-8") as handle:
        for line in handle:
            r = json.loads(line)
            if r.get("stage") == "kept":
                kept[r["case"]] = r["turn"]
            if r.get("stage") == "review":
                findings[r["case"]][r["turn"]] = r["findings"]
    first = sum(by_turn[c].get(0) == want[c] for c in want)
    final = sum(by_turn[c].get(kept.get(c, 0)) == want[c] for c in want)
    resolved = ignored = 0
    for c, turns in findings.items():
        if 0 not in turns:
            continue
        end = turns.get(kept.get(c, 0), [])
        later = {f["finding_id"] for f in end}
        for f in turns[0]:
            if f["severity"] == "advice":
                continue
            resolved += f["finding_id"] not in later
            ignored += f["finding_id"] in later
    return {
        "first_draft_exact": first,
        "final_exact": final,
        "of": len(want),
        "findings_resolved": resolved,
        "findings_still_open": ignored,
    }


def changed(run1: Path, run2: Path, trace: Path) -> list[tuple[str, str]]:
    a, b = load(run1), load(run2)
    why: dict[str, str] = {}
    with trace.open(encoding="utf-8") as handle:
        for line in handle:
            r = json.loads(line)
            if r.get("stage") == "review":
                hard = [f["check_id"] for f in r["findings"] if f["severity"] == "hard"]
                if hard:
                    why.setdefault(r["case"], hard[0])
    out = []
    for case, row in b.items():
        if case in a and money(a[case]) != money(row):
            out.append((case, why.get(case, "agent's own choice (no hard finding)")))
    return out


def run_stats(trace: Path) -> dict[str, Any]:
    cost = 0.0
    start = end = None
    rounds: Counter[int] = Counter()
    per_round: Counter[tuple[int, str]] = Counter()
    advised: set[str] = set()
    cases = set()
    with trace.open(encoding="utf-8") as handle:
        for line in handle:
            r = json.loads(line)
            if "usd" in r and "model" in r:
                cost += r["usd"]
            if "at" in r:
                start = r["at"] if start is None else min(start, r["at"])
                end = r["at"] if end is None else max(end, r["at"])
            if r.get("stage") == "review":
                rounds[r["case"]] += 1
                for f in r["findings"]:
                    per_round[r["turn"], f["severity"]] += 1
                if r.get("advice"):
                    advised.add(r["case"])
            if r.get("stage") == "done":
                cases.add(r["case"])
    return {
        "cost": cost,
        "wall_minutes": ((end or 0) - (start or 0)) / 60,
        "cases": len(cases),
        "rounds": dict(Counter(rounds.values())),
        "findings_by_round": {f"round {t} {s}": n for (t, s), n in sorted(per_round.items())},
        "advised_cases": len(advised),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run1", type=Path)
    parser.add_argument("run2", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--samples", nargs=2, type=Path)
    args = parser.parse_args()
    moved = changed(args.run1, args.run2, args.trace)
    print(json.dumps({"stats": run_stats(args.trace)}, indent=1))
    print(f"rows whose allocation changed: {len(moved)}")
    for reason, n in Counter(r for _, r in moved).most_common(8):
        print(f"  {n:4d}  {reason}  e.g. {', '.join(c for c, w in moved if w == reason)[:60]}")
    if args.samples:
        print(json.dumps({"loop_gain": loop_gain(args.samples[1])}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
