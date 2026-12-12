from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from data import DATASET
from evidence import Evidence
from rules import Case


@dataclass(frozen=True)
class Task:
    case: Case
    request: dict[str, str]
    evidence: Evidence
    root: Path = DATASET
