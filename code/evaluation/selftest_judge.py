"""Paid self-test of L4: corrupted answers must score lower and order must not decide.

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/selftest_judge.py [CASES]
"""

from __future__ import annotations

import json
import statistics
import sys

import openai
from corrupt import KINDS
from data import DATASET, ROOT, read_csv
from dotenv import load_dotenv
from evidence import Evidence, case_file
from layers import l4_judge
from llm import Session, Trace
from observe import flush
from score import held_out

from budget import Meter

OUT = ROOT / "synthetic_data" / "eval"
CASES = 4


def main() -> int:
    load_dotenv(ROOT / "code" / ".env")
    OUT.mkdir(parents=True, exist_ok=True)
    worked = read_csv(DATASET / "sample_output.csv")
    requests = read_csv(DATASET / "sample_marketing_requests.csv")
    hidden = held_out(worked)
    tuned = [c for c, r in worked.items() if c not in hidden and r["allocations_json"] != "[]"]
    with_test = [c for c in tuned if '"status":"analyzed"' in worked[c]["comparisons_json"]]
    count = int(sys.argv[1]) if len(sys.argv) > 1 else CASES
    usable = (with_test + [c for c in tuned if c not in with_test])[:count]
    session = Session(
        openai.OpenAI(max_retries=2, timeout=180),
        Meter("bakeoff", "judge-selftest"),
        Trace(OUT / "judge_selftest.trace.jsonl"),
        "",
        "low",
    )
    evidence = Evidence()
    good: list[float] = []
    bad: dict[str, list[float]] = {name: [] for name in KINDS}
    consistent = []
    marks: dict[str, object] = {}
    for case_id in usable:
        records = case_file(requests[case_id], evidence)
        row = worked[case_id]
        first_marks = l4_judge.judge(session, records, row)
        good.append(first_marks["score"])
        marks[case_id] = first_marks["marks"]
        for name, corrupt in KINDS.items():
            if name == "wrong_arm" and case_id not in with_test:
                continue
            bad[name].append(l4_judge.judge(session, records, corrupt(row))["score"])
        broken = KINDS["contradicting_rationale"](row)
        first = l4_judge.prefer(session, records, (row, broken))
        second = l4_judge.prefer(session, records, (broken, row))
        consistent.append(first == "A" and second == "B")
    means = {k: statistics.mean(v) for k, v in bad.items()}
    report = {
        "cases": usable,
        "worked_mean": statistics.mean(good),
        "corrupted_mean": means,
        "lower_count": {
            k: f"{sum(b < g for b, g in zip(v, good, strict=False))}/{len(v)}"
            for k, v in bad.items()
        },
        "worked_marks": marks,
        "right_winner_both_orders": f"{sum(consistent)}/{len(consistent)}",
    }
    (OUT / "judge_selftest.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    flush()
    paired = {k: statistics.mean(good[: len(v)]) for k, v in bad.items()}
    ok = all(means[k] < paired[k] for k in means)
    return 0 if ok and all(consistent) else 1


if __name__ == "__main__":
    sys.exit(main())
