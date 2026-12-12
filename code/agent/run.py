"""Run one design over a requests file and write the plans and the trace.

python3 main.py --design pipeline --requests IN.csv --out OUT.csv [--bucket final]

Finished rows are saved as they arrive. If any case fails, no CSV is written; run again with
--resume to do only the missing ones, or --fresh to start over.
"""

from __future__ import annotations

import argparse
import dataclasses
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openai
from checkpoint import Checkpoint
from data import DATASET, load_cases, read_csv
from decide import Design, decide
from designs import designs
from dotenv import load_dotenv
from evidence import Evidence, case_file
from form import fill
from job import Job
from llm import Session, Trace
from observe import flush
from plan import write
from settings import model
from task import Task

from budget import Meter


def run_case(task: Task, design: Design, base: Session) -> dict[str, str]:
    session = dataclasses.replace(base, case_id=task.request["case_id"])
    started = time.monotonic()
    form = fill(session, case_file(task.request, task.evidence, task.root))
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
    saved = parser.add_mutually_exclusive_group()
    saved.add_argument("--resume", action="store_true", help="keep the rows already finished")
    saved.add_argument("--fresh", action="store_true", help="discard the rows already finished")
    return parser.parse_args()


def main(wrap: Callable[[Design], Design] = lambda design: design) -> int:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    available = {name: wrap(design) for name, design in designs().items()}
    args = parse_args(list(available))
    evidence = Evidence(args.dataset)
    cases = load_cases(args.requests, args.dataset)
    requests = read_csv(args.requests)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = Checkpoint(args.out)
    if args.fresh:
        checkpoint.clear()
    done = checkpoint.load()
    if done and not args.resume:
        print(f"{len(done)} finished rows are saved; pass --resume to keep them or --fresh")
        return 2
    args.out.unlink(missing_ok=True)
    trace = Trace(args.out.with_suffix(".trace.jsonl"))
    if not done:
        trace.path.unlink(missing_ok=True)
    wanted = [c for c in requests if not args.case or c in args.case]
    client = openai.OpenAI(max_retries=2, timeout=240)
    meter = Meter(args.bucket, args.experiment or args.design)
    base = Session(client, meter, trace, model("planner"), args.effort)

    def attempt(case_id: str) -> None:
        task = Task(cases[case_id], requests[case_id], evidence, args.dataset)
        try:
            done[case_id] = run_case(task, available[args.design], base)
        except Exception as error:  # noqa: BLE001  # one case must not lose the others
            trace.write({"case": case_id, "stage": "failed", "why": [repr(error)]})
            return
        checkpoint.add(done[case_id])

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(attempt, [c for c in wanted if c not in done]))
    flush()
    missing = [c for c in wanted if c not in done]
    if missing:
        print(f"{len(missing)} of {len(wanted)} cases not finished; run again with --resume")
        return 1
    write({c: done[c] for c in wanted}, args.out)
    checkpoint.clear()
    return 0
