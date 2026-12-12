"""L1: field-level score against a worked answer."""

from __future__ import annotations

from typing import Any

from bench import parts, total
from data import parse_plan
from rules import Case, check
from score import compare


def score(case: Case, got: dict[str, str], want: dict[str, str]) -> dict[str, Any]:
    broken = check(case, parse_plan(got))
    fields = parts(got, want)
    matched = compare(got, want)
    return {
        "score": 0.0 if broken else total(fields) / 100,
        "passed": not broken and matched["same_amounts"] and matched["limit_verdicts"],
        "fields": fields,
    }
