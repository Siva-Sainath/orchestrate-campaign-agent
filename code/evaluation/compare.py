"""One line per agent run: score, rule breaks, hard cases, cost and time.

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/compare.py RUN.csv [RUN.csv ...]
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

from bench import score_all, total
from data import ROOT, cents, read_csv

SYNTHETIC = ROOT / "synthetic_data"
PASS_MARK = 95
KEY = ROOT / "code" / "evaluation" / "hard_key.json"


def spend_by_ad(row: dict[str, str]) -> dict[str, int]:
    money: dict[str, int] = {}
    for a in json.loads(row["allocations_json"]):
        money[a["ad_variant_id"]] = money.get(a["ad_variant_id"], 0) + cents(a["allocation_usd"])
    return money


def hard_right(plans: dict[str, dict[str, str]]) -> tuple[list[str], int]:
    """Against hand-checked answers, which are not an official key."""
    key = json.loads(KEY.read_text())
    wrong = [
        case_id
        for case_id, want in key.items()
        if case_id not in plans
        or spend_by_ad(plans[case_id]) != {ad: cents(usd) for ad, usd in want.items()}
    ]
    return wrong, len(key)


def trace_facts(path: Path) -> tuple[int, int, float, float]:
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    fallbacks = sum("fallback" in r for r in rows)
    sent_back = sum(r.get("stage") == "sent_back" for r in rows)
    usd = sum(r.get("usd", 0) for r in rows)
    seconds = sum(r.get("seconds", 0) for r in rows)
    return fallbacks, sent_back, usd, seconds


def main() -> int:
    tuning = read_csv(SYNTHETIC / "dev_requests.csv")
    print("run          mean  min >=95 fail  hard    fallback sentback  $/case  sec/case")
    for name in sys.argv[1:]:
        path = Path(name)
        plans = read_csv(path)
        marks = score_all(plans)
        scores = [total(marks[c]) for c in tuning]
        wrong, size = hard_right(plans)
        fallbacks, sent_back, usd, seconds = trace_facts(path.with_suffix(".trace.jsonl"))
        print(
            f"{path.stem:12} {statistics.mean(scores):4.1f} {min(scores):4.0f} "
            f"{sum(s >= PASS_MARK for s in scores):3}  {sum(s == 0 for s in scores):3}  "
            f"{size - len(wrong):2}/{size:<4} {fallbacks:5} {sent_back:8}   "
            f"{usd / len(plans):.4f}  {seconds / len(plans):5.0f}   wrong: {' '.join(wrong)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
