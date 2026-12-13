"""Does the solver reproduce the worked allocations on the development samples?

Evidence tool for the interview and the project report: not used to produce output.csv.

python3 evaluation/solver_check.py     reads stated limits once per case (cached), then solves
"""

from __future__ import annotations

import json
import sys

import openai
from allot import allot
from data import DATASET, ROOT, load_cases, parse_plan, read_csv
from dotenv import load_dotenv
from evidence import Evidence, case_file
from form import ConstraintForm, fill
from llm import Session, Trace
from task import Task

from budget import Meter

SETS = ROOT / "code" / "evaluation" / "sets_manifest.json"
CACHE = ROOT / "synthetic_data" / "v3" / "dev_forms.json"


def forms(tasks: dict[str, Task]) -> dict[str, ConstraintForm]:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    saved = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    missing = [c for c in tasks if c not in saved]
    if missing:
        client = openai.OpenAI(max_retries=2, timeout=120)
        session = Session(
            client, Meter("bakeoff", "solver"), Trace(CACHE.with_suffix(".trace.jsonl")), "", "low"
        )
        for case_id in missing:
            task = tasks[case_id]
            records = case_file(task.request, task.evidence, task.root)
            saved[case_id] = fill(session, records).model_dump()
            CACHE.write_text(json.dumps(saved, indent=1))
    return {c: ConstraintForm.model_validate(saved[c]) for c in tasks}


def main() -> int:
    load_dotenv(ROOT / "code" / ".env")
    requests = DATASET / "sample_marketing_requests.csv"
    cases, rows = load_cases(requests), read_csv(requests)
    worked = read_csv(DATASET / "sample_output.csv")
    evidence = Evidence()
    dev = json.loads(SETS.read_text())["T"]
    tasks = {c: Task(cases[c], rows[c], evidence) for c in dev}
    read = forms(tasks)
    matched = 0
    for case_id, task in tasks.items():
        want = {(a, s): c // 100 for a, s, c in parse_plan(worked[case_id]).allocations}
        got = allot(task, read[case_id])
        matched += got == want
        if got != want:
            limits = [(x.kind, x.ad_ids, x.scope_ids, x.amount) for x in read[case_id].limits]
            print(f"{case_id} {task.request['objective']}\n  want {want}\n  got  {got}")
            print(f"  limits read {limits}")
    print(f"solver matches {matched} of {len(tasks)} development samples")
    return 0


if __name__ == "__main__":
    sys.exit(main())
