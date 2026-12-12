"""Run one design over a requests file and write the plans and the trace.

python3 main.py --design graph --model gpt-6-luna --requests IN.csv --out OUT.csv
"""

from __future__ import annotations

import argparse
import dataclasses
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agentic
import freehand
import graph
import openai
import pipeline
import single
from baseline import Goal, plan, write
from data import load_cases, parse_plan, read_csv
from dotenv import load_dotenv
from evidence import Evidence
from llm import Session, Trace
from observe import flush
from rules import check
from task import Task

from budget import BudgetExceededError, Meter
from case_memory import CaseMemory

Design = Callable[[Task, Session], dict[str, str]]
DESIGNS: dict[str, Design] = {
    "single": single.solve,
    "pipeline": pipeline.solve,
    "graph": graph.solve,
    "freehand": freehand.solve,
}


def _unproven(task: Task, row: dict[str, str]) -> list[str]:
    """Every funded ad must pass the limit on numbers code computed itself."""
    passing = {
        (r.ad, r.scope)
        for r in task.evidence.results(task.request)
        if Goal.of(task.request).meets(r.secondary)
    }
    funded = {(ad, scope) for ad, scope, _ in parse_plan(row).allocations}
    return [f"limit: {pair} is not proven to pass" for pair in sorted(funded - passing)]


def guarded(task: Task, design: Design, session: Session) -> dict[str, str]:
    """A failed or illegal model plan falls back to the plain-code plan, and says so."""
    try:
        row = design(task, session)
        problems = check(task.case, parse_plan(row)) + _unproven(task, row)
        if problems:
            raise RuntimeError(f"rule break: {problems}")
    except BudgetExceededError:
        raise
    except (openai.OpenAIError, RuntimeError, ValueError, KeyError, TypeError) as error:
        session.trace.write(
            {"case": session.case_id, "stage": "fallback", "error": f"{error!r}"[:300]}
        )
        row = plan(task)
    return row


def _agent(args: argparse.Namespace, client: openai.OpenAI, meter: Meter) -> Design:
    memory = None if args.retrieval == "off" else CaseMemory.load(client, meter)
    return agentic.Agent(memory, args.retrieval).solve


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--design", choices=[*DESIGNS, "agent", "baseline"], default="agent")
    parser.add_argument("--retrieval", choices=["off", "loo", "loco"], default="loo")
    parser.add_argument("--case", help="run a single case_id from the requests file")
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default=os.environ.get("AGENT_MODEL", "gpt-6-luna"))
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--bucket", default="bakeoff")
    parser.add_argument("--workers", type=int, default=5)
    return parser.parse_args()


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    args = parse_args()
    evidence = Evidence()
    cases = load_cases(args.requests)
    requests = read_csv(args.requests)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    trace = Trace(args.out.with_suffix(".trace.jsonl"))
    trace.path.unlink(missing_ok=True)
    tasks = [Task(cases[c], r, evidence) for c, r in requests.items() if args.case in (None, c)]
    if args.design == "baseline":
        rows = [plan(t) for t in tasks]
    else:
        client = openai.OpenAI(max_retries=2, timeout=180)
        meter = Meter(args.bucket, f"{args.design}-{args.model}-{args.effort}")
        design = DESIGNS.get(args.design) or _agent(args, client, meter)
        base = Session(client, meter, trace, args.model, args.effort)
        with ThreadPoolExecutor(args.workers) as pool:
            rows = list(
                pool.map(
                    lambda t: guarded(
                        t,
                        design,
                        dataclasses.replace(base, case_id=t.request["case_id"]),
                    ),
                    tasks,
                )
            )
    write({r["case_id"]: r for r in rows}, args.out)
    flush()
    return 0
