"""A1, Microsoft Freehand: one agent with a bash tool in a container, the case files only.

The harness pays for its own model calls, so its reported cost is written to the ledger.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import casefolder
import creative
from data import ROOT
from evidence import case_file
from job import Job
from llm import Session
from plan import shape_problems
from prompts import PLAN_RULES
from settings import model

IMAGE = "freehand-eval"
WORK = ROOT / "synthetic_data" / "freehand_runs"
MAX_COST_PER_CASE = float(os.environ.get("FREEHAND_MAX_COST", "0.15"))
MAX_TURNS = 30
TIMEOUT_SECONDS = 900
TASK = f"""{PLAN_RULES}

Write the campaign plan for the single request in request.csv. Records are in case.sqlite (query
it with sqlite3 or python), the brief in brief.md. What each ad shows and says is in
creatives.json: a vision model looked at its images and video frames (speech.json holds any spoken
words). problem_statement.md and output_json.md describe the task. Save plan.json: one
object with exactly the keys and shape of schema.json. Check your arithmetic and every rule before
you finish."""


def config(cost: float) -> dict[str, Any]:
    return {
        "max_cost_usd": round(cost, 4),
        "max_turns": MAX_TURNS,
        "shell_environment_policy": {"ignore_default_excludes": False},
    }


def command(work: Path, home: Path, task: str) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        f"freehand-{work.parent.parent.name}-{work.parent.name}",
        "-v",
        f"{work}:/work",
        "-v",
        f"{home}:/freehand-home",
        "-e",
        "OPENAI_API_KEY",
        IMAGE,
        "--provider",
        "openai-responses",
        "--model",
        model("freehand"),
        "--effort",
        "medium",
        "--json",
        "-p",
        task,
    ]


def record(session: Session, output: str) -> float:
    """Copy the harness's event log into our trace; returns the cost it reported."""
    cost, asked = 0.0, ""
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "tool_start":
            asked = json.dumps(event.get("args"))
        elif kind == "tool_end":
            result = str(event.get("result"))
            seen = f"{asked}\n{result}" if event.get("name") == "view_image" else result
            session.used_tool(str(event.get("name")), asked, seen)
        elif kind == "result":
            usage = event.get("usage", {})
            cost = float(usage.get("cost_usd") or 0)
            row = {"case": session.case_id, "stage": "freehand", "kind": "harness"}
            # The harness calls the model itself, so this is the only record of that spend.
            spent = {
                "model": model("freehand"),
                "in": usage.get("input_tokens", 0),
                "cached": usage.get("cached_tokens", 0),
                "out": usage.get("output_tokens", 0),
                "usd": cost,
            }
            session.trace.write({**row, **spent, "usage": usage, "note": str(event.get("status"))})
    return cost


class Freehand:
    def __init__(self, work: Path = WORK) -> None:
        self.work = work
        self.spent: dict[str, float] = {}

    def __call__(self, job: Job) -> dict[str, Any]:
        case_id = job.task.request["case_id"]
        root = self.work / job.session.meter.experiment / case_id
        work, home = root / "work", root / "home"
        task = TASK
        if job.feedback is None:
            records = case_file(job.task.request, job.task.evidence, job.task.root)
            casefolder.build(work, records, creative.notes(job.session, records))
            self.spent[case_id] = 0.0
        else:
            (work / "violations.txt").write_text(
                "\n".join(job.feedback.violations), encoding="utf-8"
            )
            task += (
                "\n\nA check of your earlier plan.json found the problems listed in "
                "violations.txt. Work each one out again from the records and fix plan.json."
            )
        self._run(job.session, (work, home), task)
        return self._plan(work)

    def _run(self, session: Session, folders: tuple[Path, Path], task: str) -> None:
        work, home = folders
        left = MAX_COST_PER_CASE - self.spent[session.case_id]
        if left <= 0:
            raise RuntimeError("freehand cost cap for this case is used up")
        home.mkdir(parents=True, exist_ok=True)
        (home / "config.json").write_text(json.dumps(config(left)), encoding="utf-8")
        session.meter._reserve(left)
        try:
            done = subprocess.run(  # noqa: S603  # fixed image and flags; the task is our own text
                command(work, home, task),
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("freehand timed out; its whole reservation stays charged") from error
        cost = record(session, done.stdout)
        session.meter._write(cost - left, {})
        self.spent[session.case_id] += cost
        if done.returncode and not cost:
            raise RuntimeError(f"freehand failed: {done.stderr[-200:]}")

    def _plan(self, work: Path) -> dict[str, Any]:
        path = work / "plan.json"
        if not path.exists():
            raise RuntimeError("freehand wrote no plan.json")
        raw = json.loads(path.read_text(encoding="utf-8"))
        problems = shape_problems(raw)
        if problems:
            raise ValueError(f"plan.json: {'; '.join(problems[:4])}")
        return dict(raw)
