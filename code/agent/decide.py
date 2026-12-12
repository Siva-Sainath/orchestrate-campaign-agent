"""Run one design: verify, allow one repair, and never substitute a plan for the model's."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import openai
from job import Feedback, Job
from plan import not_decided, to_row
from verify import verify

from budget import BudgetExceededError

Design = Callable[[Job], dict[str, Any]]
ATTEMPTS = 2
MODEL_ERRORS = (openai.OpenAIError, RuntimeError, ValueError, KeyError, TypeError, OSError)


def decide(design: Design, job: Job) -> dict[str, str]:
    task, session = job.task, job.session
    case_id = task.request["case_id"]
    feedback = None
    violations: list[str] = []
    for attempt in range(ATTEMPTS):
        raw: dict[str, Any] = {}
        try:
            raw = design(replace(job, feedback=feedback))
            violations = verify(task, job.form, raw)
        except BudgetExceededError:
            raise
        except MODEL_ERRORS as error:
            violations = [f"error: {error!r}"[:200]]
        if not violations:
            return to_row(case_id, raw)
        stage = "sent_back" if attempt + 1 < ATTEMPTS else "not_decided"
        session.trace.write({"case": case_id, "stage": stage, "why": violations[:5]})
        feedback = Feedback(raw, violations)
    return not_decided(case_id, float(task.request["budget_usd"]), violations)
