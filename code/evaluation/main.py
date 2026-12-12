"""One entry point for checking plans.

python3 code/evaluation/main.py rules  PLANS.csv REQUESTS.csv
python3 code/evaluation/main.py score  PLANS.csv [--holdout "reason"]
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from datetime import UTC
from pathlib import Path

from data import DATASET, ROOT, load_cases, parse_plan, read_csv
from rules import check
from score import compare, diagnose, held_out, wilson

SAMPLES = DATASET / "sample_output.csv"
PEEKS = ROOT / "code" / "evaluation" / "holdout_peeks.log"


def run_rules(plans: Path, requests: Path) -> int:
    cases, rows = load_cases(requests), read_csv(plans)
    broken = 0
    for case_id, case in cases.items():
        found = check(case, parse_plan(rows[case_id])) if case_id in rows else ["no plan"]
        if found:
            broken += 1
            print(case_id, *found[:4], sep="\n  ")
    print(f"rules: {len(cases) - broken}/{len(cases)} cases clean")
    return 1 if broken else 0


def record_peek(reason: str, held: object) -> None:
    with PEEKS.open("a", encoding="utf-8") as log:
        entry = {"at": datetime.datetime.now(tz=UTC).isoformat(), "why": reason, "held": held}
        log.write(json.dumps(entry) + "\n")


def run_score(plans: Path, reason: str | None) -> int:
    want, got = read_csv(SAMPLES), read_csv(plans)
    hidden = held_out(want)
    cases = load_cases(DATASET / "sample_marketing_requests.csv")
    results = {}
    for case_id in want:
        marks = {"rules_clean": False}
        if case_id in got:
            clean = not check(cases[case_id], parse_plan(got[case_id]))
            marks = {"rules_clean": clean, **compare(got[case_id], want[case_id])}
        results[case_id] = marks

    def tally(ids: list[str]) -> tuple[int, int]:
        keys = ("rules_clean", "same_amounts", "limit_verdicts")
        return sum(all(results[i].get(k) for k in keys) for i in ids), len(ids)

    dev = [c for c in want if c not in hidden]
    for name in results[dev[0]]:
        print(f"{name:18} {sum(results[c].get(name, False) for c in dev)}/{len(dev)} dev")
    failed = [c for c in dev if not all(results[c].values())]
    print("dev cases to inspect:", " ".join(failed) or "none")
    passed, total = tally(dev)
    low, high = wilson(passed, total)
    print(f"dev core pass {passed}/{total} (95% range {low:.0%}-{high:.0%})")
    if reason:
        held = tally(sorted(hidden))
        record_peek(reason, held)
        low, high = wilson(*held)
        print(f"held-back {held[0]}/{held[1]} (95% range {low:.0%}-{high:.0%})")
        print(diagnose((passed, total), held))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    rules = commands.add_parser("rules")
    rules.add_argument("plans", type=Path)
    rules.add_argument("requests", type=Path)
    score = commands.add_parser("score")
    score.add_argument("plans", type=Path)
    score.add_argument("--holdout", metavar="REASON")
    args = parser.parse_args()
    if args.command == "rules":
        return run_rules(args.plans, args.requests)
    return run_score(args.plans, args.holdout)


if __name__ == "__main__":
    sys.exit(main())
