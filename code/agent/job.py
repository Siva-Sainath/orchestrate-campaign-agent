"""What a design is given: the case, a metered session, the stated limits and any feedback."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from form import ConstraintForm
from llm import Session
from task import Task


@dataclass(frozen=True)
class Feedback:
    previous: dict[str, Any]
    violations: list[str]


@dataclass(frozen=True)
class Job:
    task: Task
    session: Session
    form: ConstraintForm
    feedback: Feedback | None = None
