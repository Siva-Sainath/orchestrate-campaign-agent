"""Score one run and record score, grounding, cost, speed and failures together.

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/scoreboard.py PLANS.csv "label"
"""

from __future__ import annotations

import datetime
import json
import sys
from datetime import UTC
from pathlib import Path

from bench import score_all, total
from data import DATASET, read_csv
from evidence import Evidence, case_file
from grounding import grounded
from score import held_out

BOARD = Path(__file__).with_name("scoreboard.tsv")
HEADER = "at config score funding metrics evidence comparisons grounded usd sec_per_case fallbacks"


def main() -> int:
    plans_path, label = Path(sys.argv[1]), sys.argv[2]
    plans = read_csv(plans_path)
    hidden = held_out(read_csv(DATASET / "sample_output.csv"))
    marks = [m for c, m in score_all(plans).items() if c not in hidden]
    requests = read_csv(DATASET / "sample_marketing_requests.csv")
    evidence = Evidence()
    checks = [
        grounded(row, case_file(requests[c], evidence)) for c, row in plans.items() if c in requests
    ]
    trace_path = plans_path.with_suffix(".trace.jsonl")
    lines = trace_path.read_text().splitlines() if trace_path.exists() else []
    trace = [json.loads(line) for line in lines]
    mean = {k: sum(m[k] for m in marks) / len(marks) for k in marks[0]}
    said = sum(t for _, t in checks)
    row = [
        datetime.datetime.now(tz=UTC).isoformat(timespec="seconds"),
        label,
        f"{sum(map(total, marks)) / len(marks):.1f}",
        *(f"{mean[k]:.2f}" for k in ("funding", "metrics", "evidence", "comparisons")),
        f"{sum(s for s, _ in checks) / said:.3f}" if said else "n/a",
        f"{sum(t.get('usd', 0) for t in trace):.4f}",
        f"{sum(t.get('seconds', 0) for t in trace) / len(plans):.1f}",
        str(sum(t["stage"] == "fallback" for t in trace)),
    ]
    if not BOARD.exists():
        BOARD.write_text("\t".join(HEADER.split()) + "\n", encoding="utf-8")
    with BOARD.open("a", encoding="utf-8") as handle:
        handle.write("\t".join(row) + "\n")
    print("  ".join(f"{h}={v}" for h, v in zip(HEADER.split()[1:], row[1:], strict=True)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
