"""Score one finished run on every layer that applies, and push each score to Langfuse.

python3 evaluation/evaluate.py RUN.csv --requests IN.csv --name pipeline_S [--judge]

Writes synthetic_data/eval/NAME.summary.json and adds score rows to the run's trace.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import openai
from data import DATASET, ROOT, load_cases, read_csv
from dotenv import load_dotenv
from evidence import Evidence, case_file
from form import ConstraintForm
from layers import l0_contract, l1_samples, l2_verifiable, l4_judge, l6_trajectory
from layers.rows import cited, decided
from llm import Session, Trace
from observe import flush, score
from task import Task

from budget import Meter

OUT = ROOT / "synthetic_data" / "eval"
LAYERS = ("l0", "l1", "l2", "l4", "l6")


def read_events(run: Path) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for line in run.with_suffix(".trace.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row.get("stage") != "score":
            found.setdefault(row["case"], []).append(row)
    return found


def stated_form(events: list[dict[str, Any]]) -> ConstraintForm:
    done = next((e for e in events if e.get("stage") == "done"), None)
    return ConstraintForm.model_validate(done["form"]) if done else ConstraintForm(limits=[])


def worked_answers(requests: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """Case numbers repeat across files, so the whole request must match."""
    samples = read_csv(DATASET / "sample_marketing_requests.csv")
    answers = read_csv(DATASET / "sample_output.csv")
    return {c: answers[c] for c, r in requests.items() if samples.get(c) == r}


class Grader:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.evidence = Evidence(args.dataset)
        self.cases = load_cases(args.requests, args.dataset)
        self.requests = read_csv(args.requests)
        self.worked = worked_answers(self.requests)
        self.events = read_events(args.run)
        OUT.mkdir(parents=True, exist_ok=True)
        self.session = Session(
            openai.OpenAI(max_retries=2, timeout=180),
            Meter("bakeoff", "eval"),
            Trace(OUT / f"{args.name}.eval.trace.jsonl"),
            "",
            "low",
        )

    def grade(self, case_id: str, row: dict[str, str]) -> dict[str, Any]:
        task = Task(self.cases[case_id], self.requests[case_id], self.evidence, self.args.dataset)
        events = self.events.get(case_id, [])
        session = replace(self.session, case_id=case_id)
        records = case_file(task.request, task.evidence, task.root)
        graded = l2_verifiable.Graded(task, stated_form(events), row)
        said = l2_verifiable.claims(session, row) if decided(row) else []
        two = l2_verifiable.score(graded, said)
        known = set().union(
            *(
                {str(r.get(k)) for r in records[s]}
                for s, k in (
                    ("scopes", "scope_id"),
                    ("ads", "ad_id"),
                    ("deliveries", "delivery_id"),
                    ("outcome_reports", "report_id"),
                    ("secondary_reports", "report_id"),
                    ("ab_tests", "comparison_id"),
                    ("ad_limits", "limit_id"),
                    ("video_segments", "segment_report_id"),
                )
            )
        )
        needed = l6_trajectory.needed_ids(records, task.evidence.results(task.request))
        path = l6_trajectory.score(events, l6_trajectory.Facts(needed, known, cited(row)))
        found: dict[str, Any] = {
            "decided": decided(row),
            "l0": float(not l0_contract.problems(row)),
            "l2": two["score"] if decided(row) else 0.0,
            "l2_parts": two["parts"],
            "violations": two["violations"],
            "unheld": two["unheld"],
            "claims": len(said),
            "l6": path["score"],
            "l6_parts": path["parts"],
            "tool_calls": path["tool_calls"],
            "repair_turns": path["repair_turns"],
            "usd": sum(e.get("usd", 0) for e in events),
            "seconds": next((e["wall_seconds"] for e in events if "wall_seconds" in e), None),
        }
        if case_id in self.worked:
            one = l1_samples.score(task.case, row, self.worked[case_id])
            found.update(l1=one["score"], l1_passed=one["passed"], l1_fields=one["fields"])
        if self.args.judge:
            judged = l4_judge.judge(session, records, row) if decided(row) else None
            found["l4"] = judged["score"] if judged else 0.0
            found["l4_marks"] = judged["marks"] if judged else None
        return found

    def publish(self, scores: dict[str, dict[str, Any]]) -> None:
        with self.args.run.with_suffix(".trace.jsonl").open("a", encoding="utf-8") as handle:
            for case_id, found in scores.items():
                for layer in LAYERS:
                    if layer in found:
                        entry = {"case": case_id, "stage": "score", "layer": layer}
                        handle.write(json.dumps({**entry, "value": found[layer]}) + "\n")
                        score(f"{self.args.name}:{case_id}", layer, found[layer])


def summary(scores: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows = list(scores.values())
    means = {
        k: statistics.mean(r[k] for r in rows if k in r)
        for k in (*LAYERS, "usd", "tool_calls", "repair_turns")
        if any(k in r for r in rows)
    }
    parts = {
        f"{group}_{name}": statistics.mean(r[group][name] for r in rows)
        for group in ("l2_parts", "l6_parts")
        for name in rows[0][group]
    }
    seconds = [r["seconds"] for r in rows if r["seconds"] is not None]
    return {
        **means,
        **parts,
        "n": len(rows),
        "not_decided": sum(not r["decided"] for r in rows),
        "with_violations": sum(bool(r["violations"]) for r in rows),
        "l1_passed": sum(bool(r.get("l1_passed")) for r in rows),
        "l1_cases": sum("l1" in r for r in rows),
        "seconds": statistics.mean(seconds) if seconds else None,
        "cases": scores,
    }


def main() -> int:
    load_dotenv(ROOT / "code" / ".env")
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--name", required=True)
    parser.add_argument("--judge", action="store_true")
    args = parser.parse_args()
    grader = Grader(args)
    plans = read_csv(args.run)
    with ThreadPoolExecutor(5) as pool:
        found = pool.map(lambda item: (item[0], grader.grade(*item)), plans.items())
    scores = dict(found)
    grader.publish(scores)
    result = summary(scores)
    (OUT / f"{args.name}.summary.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "cases"}, indent=1))
    flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
