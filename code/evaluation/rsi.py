"""Run a design with the evaluator in the loop: check, hand back what failed, let it revise.

python3 evaluation/rsi.py --design graph --requests R.csv --out OUT.csv --rounds 2

The feedback uses only checks that need no answer key, and it never states the right figure: the
model has to redo its own work. Because these are the same checks as layer L2, L2 is inflated for
looped runs; compare them on L1 and on a judge that gave no feedback.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from typing import Any

import run
from decide import MODEL_ERRORS, Design
from job import Feedback, Job
from layers import l2_verifiable as l2
from plan import to_row
from verify import verify


def problems(job: Job, row: dict[str, str]) -> list[str]:
    task, form = job.task, job.form
    values = l2._values(form)
    said = {
        (m["ad_variant_id"], m["scope"]["scope_id"]): m
        for m in json.loads(row["decision_metrics_json"])
    }
    found = []
    for r in task.evidence.results(task.request):
        mine = said.get((r.ad, r.scope))
        if mine is None:
            found.append(f"metrics: no row for {r.ad} in {r.scope}, which delivered")
        elif l2._metric_marks(task, r, {**mine, "want": l2.computed_primary(task, r, values)}) < 1:
            found.append(
                f"metrics: your row for {r.ad} in {r.scope} disagrees with the records. Recompute "
                "its value, status, second rate and whether it meets the limit."
            )
    if l2.comparisons_valid(task, row) < 1:
        found.append("comparisons: an analyzed comparison names an arm or test that does not exist")
    claimed = l2.claims(job.session, row)
    known = l2.traceable(task, form, row)
    found += [
        f"text: '{c['quote']}' cannot be traced to the records or contradicts your plan"
        for c in l2.unheld(l2.Graded(task, form, row), claimed, known)
    ]
    return found


def _revision(job: Job, design: Design, previous: Feedback) -> tuple[dict[str, Any], list[str]]:
    """A verified revision and what is still wrong with it; raises if it cannot be had."""
    better = design(replace(job, feedback=previous))
    broken = verify(job.task, job.form, better)
    if broken:
        raise ValueError(f"revision broke a rule: {broken[0]}")
    return better, problems(job, to_row(job.task.request["case_id"], better))


def looped(design: Design, rounds: int) -> Design:
    """Keep the best verified plan; stop as soon as a revision is not strictly better."""

    def revise(job: Job) -> dict[str, Any]:
        raw = design(job)
        if verify(job.task, job.form, raw):
            return raw
        case_id, trace = job.session.case_id, job.session.trace
        try:
            found = problems(job, to_row(job.task.request["case_id"], raw))
            for turn in range(rounds):
                if not found:
                    break
                entry = {"case": case_id, "stage": "review", "turn": turn, "why": found[:6]}
                trace.write(entry)
                better, left = _revision(job, design, Feedback(raw, found))
                if len(left) >= len(found):
                    break
                raw, found = better, left
        except MODEL_ERRORS as error:
            trace.write({"case": case_id, "stage": "review_dropped", "why": [repr(error)[:200]]})
        return raw

    return revise


def main() -> int:
    at = sys.argv.index("--rounds")
    rounds = int(sys.argv[at + 1])
    del sys.argv[at : at + 2]
    return run.main(lambda design: looped(design, rounds))


if __name__ == "__main__":
    sys.exit(main())
