"""Run one design over a requests file and write the plans and the trace.

python3 main.py --design pipeline --requests IN.csv --out OUT.csv
"""

from __future__ import annotations

import argparse
import dataclasses
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openai
from data import DATASET, load_cases, read_csv
from decide import Design, decide
from designs import designs
from dotenv import load_dotenv
from evidence import Evidence, case_file
from form import fill
from job import Job
from llm import Session, Trace
from observe import flush
from plan import not_decided, write
from settings import model
from task import Task

from budget import Meter


def run_case(task: Task, design: Design, base: Session) -> dict[str, str]:
    session = dataclasses.replace(base, case_id=task.request["case_id"])
    started = time.monotonic()
    try:
        form = fill(session, case_file(task.request, task.evidence, task.root))
    except (openai.OpenAIError, ValueError, KeyError) as error:
        session.trace.write({"case": session.case_id, "stage": "not_decided", "why": [repr(error)]})
        return not_decided(session.case_id, float(task.request["budget_usd"]), [repr(error)])
    row = decide(design, Job(task, session, form))
    session.trace.write(
        {
            "case": session.case_id,
            "stage": "done",
            "wall_seconds": round(time.monotonic() - started, 1),
            "form": form.model_dump(),
            "note": "case finished",
        }
    )
    return row


def parse_args(names: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--design", choices=names, required=True)
    parser.add_argument("--case", action="append", help="run only these case_ids")
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--bucket", default="bakeoff")
    parser.add_argument("--experiment", help="spend ledger name; defaults to the design")
    parser.add_argument("--workers", type=int, default=4)
    return parser.parse_args()


def main(wrap: Callable[[Design], Design] = lambda design: design) -> int:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    available = {name: wrap(design) for name, design in designs().items()}
    args = parse_args(list(available))
    evidence = Evidence(args.dataset)
    cases = load_cases(args.requests, args.dataset)
    requests = read_csv(args.requests)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    trace = Trace(args.out.with_suffix(".trace.jsonl"))
    trace.path.unlink(missing_ok=True)
    tasks = [
        Task(cases[c], r, evidence, args.dataset)
        for c, r in requests.items()
        if not args.case or c in args.case
    ]
    client = openai.OpenAI(max_retries=2, timeout=240)
    meter = Meter(args.bucket, args.experiment or args.design)
    base = Session(client, meter, trace, model("planner"), args.effort)
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(lambda t: run_case(t, available[args.design], base), tasks))
    write({r["case_id"]: r for r in rows}, args.out)
    flush()
    return 0
