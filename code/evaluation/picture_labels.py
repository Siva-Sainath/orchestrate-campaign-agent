"""Score a run's picture-rule decisions against tests/golden/pictures.json. No model call.

python3 evaluation/picture_labels.py RUN.csv
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

LABELS = Path(__file__).resolve().parents[1] / "tests" / "golden" / "pictures.json"


def score(run_path: Path) -> dict[str, int]:
    csv.field_size_limit(sys.maxsize)
    labels = json.loads(LABELS.read_text())["cases"]
    with run_path.open(newline="", encoding="utf-8") as handle:
        rows = {r["case_id"]: r for r in csv.DictReader(handle)}
    tally = {"fundable_funded": 0, "fundable_missed": 0, "blocked_kept_out": 0, "blocked_funded": 0}
    for case_id, label in sorted(labels.items()):
        if case_id not in rows:
            continue
        funded = {a["ad_variant_id"] for a in json.loads(rows[case_id]["allocations_json"])}
        hit = bool(funded & set(label["fundable"]))
        if label["fundable"]:
            tally["fundable_funded" if hit else "fundable_missed"] += 1
            if not hit:
                print(f"missed  {case_id}: should fund one of {label['fundable']}")
        for ad in label["blocked"]:
            bad = ad in funded
            tally["blocked_funded" if bad else "blocked_kept_out"] += 1
            if bad:
                print(f"wrongly funded  {case_id}: {ad}")
    return tally


if __name__ == "__main__":
    print(score(Path(sys.argv[1])))
