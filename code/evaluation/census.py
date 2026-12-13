"""Which kinds of question do the scored requests ask that the samples never show?

Evidence tool for the interview and the project report: not used to produce output.csv.
"""

from __future__ import annotations

import re
import sys

from data import DATASET, read_csv

KINDS = {
    "all-or-nothing block booking": r"block|full-budget|partial",
    "forecast or projected count": r"project|forecast|round .*down",
    "value per order written in the question": r"signed (contribution|value)|per qualifying unit",
    "incentive cost": r"incentive",
    "test price or fee": r"\bfee\b|test (price|cost)|price per arm|per arm",
    "corrected or late reports": r"correct|revis|reconcil|late |disagree",
    "audience language": r"language|spanish|hindi|korean|japanese",
    "creative question": r"creative|opening|video|image|caption|headline",
    "completed or proposed test": r"\btest|comparison|a/b",
}


def share(pattern: str, rows: dict[str, dict[str, str]]) -> int:
    return sum(bool(re.search(pattern, r["question"], re.IGNORECASE)) for r in rows.values())


def main() -> int:
    scored = read_csv(DATASET / "marketing_requests.csv")
    samples = read_csv(DATASET / "sample_marketing_requests.csv")
    print(f"{'kind of question':42}{'scored':>8}{'samples':>9}")
    for name, pattern in KINDS.items():
        print(
            f"{name:42}{share(pattern, scored):>5}/{len(scored)}"
            f"{share(pattern, samples):>6}/{len(samples)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
