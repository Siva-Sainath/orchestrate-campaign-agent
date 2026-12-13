"""Count contradictions in a finished run (T10): run-1 rows through the new checks, or run 2.

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/replay.py RUN.csv RUN.trace.jsonl [--requests ../dataset/marketing_requests.csv]

Each count is a number of cases, listed with three example case_ids. Nothing here calls a model.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
sys.path[:0] = [str(CODE / "core"), str(CODE / "agent"), str(CODE)]

import comparisons  # noqa: E402
import creative_fields  # noqa: E402
from data import DATASET, load_cases, parse_plan, read_csv  # noqa: E402
from evidence import Evidence, case_file  # noqa: E402
from form import ConstraintForm  # noqa: E402
from rowmodel import problems  # noqa: E402
from rulecheck import in_cache  # noqa: E402
from rules import check  # noqa: E402
from verify import stated, unproven  # noqa: E402

MAX_EXAMPLES = 3


def forms_and_disputes(trace: Path) -> tuple[dict[str, ConstraintForm], dict[str, int]]:
    forms: dict[str, ConstraintForm] = {}
    disputes: dict[str, int] = defaultdict(int)
    with trace.open(encoding="utf-8") as handle:
        for line in handle:
            r = json.loads(line)
            if r.get("stage") == "done":
                forms[r["case"]] = ConstraintForm.model_validate(
                    {k: v for k, v in r["form"].items() if k in ("limits", "notes")}
                )
            elif r.get("stage") == "tool" and r.get("tool") == "plan_allocation":
                disputes[r["case"]] += bool(json.loads(r["args"]).get("disputed"))
    return forms, disputes


def _funded(row: dict[str, str]) -> dict[tuple[str, str], int]:
    return {
        (a["ad_variant_id"], a["scope"]["scope_id"]): a["allocation_usd"]
        for a in json.loads(row["allocations_json"])
    }


def count(csv_path: Path, trace: Path, requests: Path) -> dict[str, list[str]]:
    rows = read_csv(csv_path)
    cases = load_cases(requests)
    reqs = read_csv(requests)
    forms, disputes = forms_and_disputes(trace)
    ev = Evidence()
    found: dict[str, list[str]] = defaultdict(list)
    from allot import why_not  # noqa: PLC0415  # imports data modules
    from task import Task  # noqa: PLC0415

    for case_id, row in rows.items():
        task = Task(cases[case_id], reqs[case_id], ev)
        form = forms.get(case_id, ConstraintForm(limits=[]))
        funded = _funded(row)
        records = case_file(reqs[case_id], ev)
        plan = parse_plan(row)
        if disputes.get(case_id):
            found["case used a dispute"].append(case_id)
        if any(x.kind == "exclude" and x.covers(*p) for x in form.limits for p in funded):
            found["excluded-but-funded"].append(case_id)
        if any(
            x.kind == "exclude" and x.source == "limit_note" and x.covers(*p)
            for x in form.limits
            for p in funded
        ):
            found["note-excluded-but-funded"].append(case_id)
        if stated(form, {k: v * 100 for k, v in funded.items()}):
            found["stated limit broken"].append(case_id)
        results = {(r.ad, r.scope): r for r in ev.results(reqs[case_id])}
        if unproven(task, {k: v * 100 for k, v in funded.items()}, list(results.values())):
            found["secondary breach (funded, not proven)"].append(case_id)
        if any(why_not(task, form, results[k]) for k in funded if k in results):
            found["funded but code says not fundable"].append(case_id)
        if check(cases[case_id], plan):
            found["core rules broken"].append(case_id)
        if problems(row):
            found["row shape problem"].append(case_id)
        _comparison_counts(row, (case_id, records, ev), found)
        _claim_counts(row, (case_id, records), found)
    return found


def _comparison_counts(
    row: dict[str, str], where: tuple[str, dict[str, Any], Evidence], found: dict[str, list[str]]
) -> None:
    case_id, records, ev = where
    tests: dict[str, set[str]] = defaultdict(set)
    for t in records["ab_tests"]:
        tests[t["comparison_id"]].add(t["arm_id"])
    for entry in json.loads(row["comparisons_json"]):
        if entry.get("fits_budget") is False and entry.get("estimated_cost_usd") is None:
            found["null cost but fits_budget false"].append(case_id)
        if entry["status"] != "analyzed":
            continue
        cid = entry.get("comparison_id")
        if cid not in tests or not set(entry["arms"]) <= tests[cid]:
            found["bad comparison id or arms typed as text"].append(case_id)
            continue
        total = sum(t["comparison_id"] == cid for t in ev.tests)
        visible = sum(t["comparison_id"] == cid for t in records["ab_tests"])
        if not comparisons.verdict(records, total - visible, cid).valid:
            found["analyzed comparison is invalid"].append(case_id)


def _claim_counts(
    row: dict[str, str], where: tuple[str, dict[str, Any]], found: dict[str, list[str]]
) -> None:
    case_id, records = where
    ads = {a["ad_id"]: a for a in records["ads"]}
    for rec in json.loads(row["creative_recommendations_json"]):
        ad = ads.get(rec.get("ad_variant_id") or "")
        if ad is None:
            continue
        ref = (rec.get("reference") or "").strip()
        if not ref:
            found["creative claim cites nothing"].append(case_id)
        elif not any(c.isdigit() for c in ref) and not in_cache(ad, ref):
            found["creative citation not in the cache"].append(case_id)
    funded_ads = {a["ad_variant_id"] for a in json.loads(row["allocations_json"])}
    for ad_id in funded_ads:
        fields = creative_fields.fields(ad_id)
        if fields and any(c.upper() not in {"USD", "$", "US$"} for c in fields.currencies):
            found["funded ad shows non-USD prices"].append(case_id)
            break


def table(found: dict[str, list[str]], total: int) -> str:
    lines = ["| count | cases | of | examples |", "|---|---:|---:|---|"]
    for name, cases in sorted(found.items()):
        unique = sorted(set(cases), key=lambda c: int(c.split("_")[1]))
        lines.append(f"| {name} | {len(unique)} | {total} | {', '.join(unique[:MAX_EXAMPLES])} |")
    return "\n".join(lines)


def schema_diff(csv_path: Path) -> str:
    """Object keys per column in the run that the worked samples do not use (must be empty)."""
    import csv  # noqa: PLC0415

    from rowmodel import key_sets  # noqa: PLC0415

    def load(path: Path) -> list[dict[str, str]]:
        return list(csv.DictReader(path.read_text(encoding="utf-8").splitlines(keepends=True)))

    mine, sample = key_sets(load(csv_path)), key_sets(load(DATASET / "sample_output.csv"))
    extra = {c: sorted(mine[c] - sample[c]) for c in mine if mine[c] - sample[c]}
    return f"keys in the run but not in sample_output.csv: {extra or 'none'}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--requests", type=Path, default=DATASET / "marketing_requests.csv")
    args = parser.parse_args()
    found = count(args.csv, args.trace, args.requests)
    print(table(found, len(read_csv(args.csv))))
    print(schema_diff(args.csv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
