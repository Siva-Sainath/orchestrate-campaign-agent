"""Hallucination check: do the IDs and numbers in a plan's prose exist in the records?

Evidence tool for the interview and the project report: not used to produce output.csv.
"""

from __future__ import annotations

import json
import re
from typing import Any

ID = re.compile(r"\b(?:ad|arm|scope|delivery|ab-test|outcome-report|secondary-report)_\d+\b")
NUMBER = re.compile(r"(?<![\w.-])\d+(?:\.\d+)?")


def _numbers(text: str) -> set[float]:
    return {round(float(n), 2) for n in NUMBER.findall(ID.sub(" ", text.replace(",", "")))}


def claims(row: dict[str, str]) -> str:
    prose = [row["rationale"]]
    prose += [c.get("finding") or "" for c in json.loads(row["comparisons_json"])]
    prose += [c.get("decision_rule") or "" for c in json.loads(row["comparisons_json"])]
    prose += [
        c.get("proposed_change") or "" for c in json.loads(row["creative_recommendations_json"])
    ]
    prose += [e.get("detail") or "" for e in json.loads(row["evidence_refs_json"])]
    return " ".join(prose)


def grounded(row: dict[str, str], records: dict[str, Any]) -> tuple[int, int]:
    """(supported, total) IDs and numbers found in the prose."""
    known = json.dumps(records, default=str) + row["decision_metrics_json"]
    known += row["allocations_json"] + row["unallocated_budget_usd"]
    text = claims(row)
    ids = set(ID.findall(text))
    figures = _numbers(text)
    allowed = _numbers(known)
    supported = sum(i in known for i in ids) + sum(f in allowed for f in figures)
    return supported, len(ids) + len(figures)
