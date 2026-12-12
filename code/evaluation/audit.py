"""Check every plan in a run against the money rules; no answer key needed.

python3 evaluation/audit.py PLANS.csv [REQUESTS.csv]
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from data import DATASET, load_cases, parse_plan, read_csv
from rules import check


def problems_in(run: dict[str, dict[str, str]], requests: Path) -> dict[str, list[str]]:
    """One entry per requested case; an empty list means no rule was broken."""
    cases = load_cases(requests)
    return {
        case_id: check(case, parse_plan(run[case_id])) if case_id in run else ["no plan"]
        for case_id, case in cases.items()
    }


def main() -> int:
    requests = Path(sys.argv[2]) if len(sys.argv) > 2 else DATASET / "marketing_requests.csv"  # noqa: PLR2004
    run = read_csv(Path(sys.argv[1]))
    found = problems_in(run, requests)
    broken = {c: p for c, p in found.items() if p}
    nothing = sum(json.loads(r["allocations_json"]) == [] for r in run.values())
    kinds = Counter(p.split(":")[0] for ps in broken.values() for p in ps)
    print(f"cases {len(found)} | broke a rule {len(broken)} | funded nothing {nothing}")
    print("breaks by rule:", dict(kinds))
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
