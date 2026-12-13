"""Free ablation on run 1: how many of the 500 each fix would have flagged (Block 5).

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/ablation.py RUN1.csv RUN1.trace.jsonl

A fix that changes what the model does cannot be replayed without a paid call, so the table says
UNKNOWN there. Counts that only need the records and the finished rows are exact.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
sys.path[:0] = [str(CODE / "core"), str(CODE / "agent"), str(CODE / "evaluation"), str(CODE)]

import creative_fields  # noqa: E402
import replay  # noqa: E402
from data import DATASET, read_csv  # noqa: E402
from evidence import Evidence, case_file, newest_notes  # noqa: E402


def examples(cases: list[str]) -> str:
    unique = sorted(set(cases), key=lambda c: int(c.split("_")[1]))
    return f"{len(unique)} ({', '.join(unique[:3])})"


def main() -> int:
    csv_path, trace = Path(sys.argv[1]), Path(sys.argv[2])
    requests = DATASET / "marketing_requests.csv"
    counts = replay.count(csv_path, trace, requests)
    reqs, ev = read_csv(requests), Evidence()
    rows = read_csv(csv_path)
    own: dict[str, list[str]] = defaultdict(list)
    for case_id, request in reqs.items():
        records = case_file(request, ev)
        if len(records["ad_limits"]) > len(newest_notes(records["ad_limits"], request["as_of"])):
            own["newest_notes"].append(case_id)
        if records["video_segments"]:
            own["video_segments"].append(case_id)
        for rec in json.loads(rows[case_id]["creative_recommendations_json"]):
            fields = creative_fields.fields(rec.get("ad_variant_id") or "")
            said = (rec.get("proposed_change") or "").lower()
            if fields and any(c.lower() in said for c in fields.claims if c.strip()):
                own["safety_claims"].append(case_id)
    skipped = _advisor_skipped(trace)
    table: list[tuple[str, str, str]] = [
        (
            "newest_notes (F1)",
            examples(own["newest_notes"]),
            "cases where a superseded note was in effect",
        ),
        ("must_show_limit (F2)", "UNKNOWN", "needs the new reader (paid) to find show-rules"),
        (
            "no_exclusion_disputes (F3)",
            examples(counts["note-excluded-but-funded"]),
            "note exclusion funded",
        ),
        (
            "pre_dispute_check (F4)",
            examples(counts["stated limit broken"]),
            "stated limit broken in the funded plan",
        ),
        (
            "writer_limits (F5)",
            examples(counts["row shape problem"] + counts["stated limit broken"]),
            "row-model or stated-limit failures",
        ),
        (
            "comparison_rejects (F6)",
            examples(counts["analyzed comparison is invalid"]),
            "analyzed but invalid comparison",
        ),
        (
            "citation_check (F7)",
            examples(
                counts["creative citation not in the cache"]
                + counts["creative claim cites nothing"]
            ),
            "cites nothing or not in cache",
        ),
        (
            "computed_test_fields (F8)",
            examples(counts["null cost but fits_budget false"]),
            "null cost with fits_budget false",
        ),
        ("advisor_on_fail (F9)", examples(skipped), "cases where no round was advised"),
        (
            "secondary_guard (F10)",
            examples(counts["secondary breach (funded, not proven)"]),
            "funded without a proven second metric",
        ),
        (
            "safety_claims (F11)",
            examples(own["safety_claims"]),
            "recommendation repeats an ad claim",
        ),
        (
            "pending_and_as_of (F12)",
            "0",
            "no brief has a dated line; no record after as_of reaches a model (tests/test_gate.py)",
        ),
        (
            "video_segments (F13)",
            examples(own["video_segments"]),
            "cases with segment rows now computed in code",
        ),
        (
            "metric_rows (F14)",
            "off by default",
            "the 37 worked samples list every result (270 of 270)",
        ),
        ("request_asks (F15)", "UNKNOWN", "needs the new reader (paid)"),
    ]
    print("| flag | flagged of 500 (examples) | what is counted |\n|---|---|---|")
    for name, flagged, what in table:
        print(f"| {name} | {flagged} | {what} |")
    return 0


def _advisor_skipped(trace: Path) -> list[str]:
    advised: dict[str, bool] = defaultdict(bool)
    with trace.open(encoding="utf-8") as handle:
        for line in handle:
            r: dict[str, Any] = json.loads(line)
            if r.get("stage") == "review":
                advised[r["case"]] = advised[r["case"]] or r.get("advice") is not None
    return [c for c, ok in advised.items() if not ok]


if __name__ == "__main__":
    sys.exit(main())
