"""Run the agent over a requests file and write the plans and the trace.

python3 code/main.py

With no flags: all 500 scored requests, the model from AGENT_MODEL (see settings.py), at most two
rounds, finished rows resumed, output.csv at the repository root, spend bucket run2.
Finished rows are saved as they arrive. If any case fails, no CSV is written; run again to do only
the missing ones, or pass --fresh to start over.
"""

from __future__ import annotations

import argparse
import dataclasses
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openai
from checkpoint import Checkpoint
from data import DATASET, ROOT, load_cases, parse_plan, read_csv
from dotenv import load_dotenv
from evidence import Evidence, case_file
from form import fill
from harness import solve_case
from llm import Session, Trace
from observe import flush
from plan import write
from rowmodel import problems
from rules import check
from settings import model
from task import Task

from budget import Meter


def run_case(task: Task, base: Session) -> dict[str, str]:
    session = dataclasses.replace(base, case_id=task.request["case_id"])
    started = time.monotonic()
    form = fill(session, case_file(task.request, task.evidence, task.root))
    row = solve_case(task, session, form)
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", action="append", help="run only these case_ids")
    parser.add_argument("--requests", type=Path, default=DATASET / "marketing_requests.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "output.csv")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--bucket", default="run2", help="spend cap: bakeoff, run1, run2")
    parser.add_argument("--experiment", default="agent", help="spend ledger name")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true", help="the default; kept for old scripts")
    parser.add_argument("--fresh", action="store_true", help="discard the rows already finished")
    return parser.parse_args()


def refusal(args: argparse.Namespace) -> str | None:
    """Why this run cannot start, checked before any file is written or any client is built."""
    if not args.dataset.is_dir():
        return f"dataset folder not found: {args.dataset}"
    if not args.requests.is_file():
        return f"requests file not found: {args.requests}"
    known = read_csv(args.requests)
    if not known:
        return f"no requests in {args.requests}"
    unknown = [c for c in args.case or [] if c not in known]
    if unknown:
        return f"unknown case_id: {', '.join(unknown)}"
    return None


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    args = parse_args()
    if problem := refusal(args):
        print(problem)
        return 2
    evidence = Evidence(args.dataset)
    cases = load_cases(args.requests, args.dataset)
    requests = read_csv(args.requests)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = Checkpoint(args.out)
    if args.fresh:
        checkpoint.clear()
    done = checkpoint.load()
    args.out.unlink(missing_ok=True)
    trace = Trace(args.out.with_suffix(".trace.jsonl"))
    if not done:
        trace.path.unlink(missing_ok=True)
    wanted = [c for c in requests if not args.case or c in args.case]
    client = openai.OpenAI(max_retries=2, timeout=240)
    meter = Meter(args.bucket, args.experiment)
    base = Session(client, meter, trace, model("planner"), args.effort)

    def attempt(case_id: str) -> None:
        task = Task(cases[case_id], requests[case_id], evidence, args.dataset)
        try:
            done[case_id] = run_case(task, base)
        except Exception as error:  # noqa: BLE001  # one case must not lose the others
            trace.write({"case": case_id, "stage": "failed", "why": [repr(error)]})
            return
        checkpoint.add(done[case_id])

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(attempt, [c for c in wanted if c not in done]))
    flush()
    missing = [c for c in wanted if c not in done]
    if missing:
        print(f"{len(missing)} of {len(wanted)} cases not finished; run the same command again")
        return 1
    broken = {c: check(cases[c], parse_plan(done[c])) + problems(done[c]) for c in wanted}
    broken = {c: problems for c, problems in broken.items() if problems}
    if broken:
        print(
            f"refusing to write: {len(broken)} rows break a rule, e.g. {next(iter(broken.items()))}"
        )
        return 1
    write({c: done[c] for c in wanted}, args.out)
    checkpoint.clear()
    return 0
