"""Deliberately broken copies of a good plan, for testing the evaluator itself.

Evidence tool for the interview and the project report: not used to produce output.csv.
"""

from __future__ import annotations

import json


def contradicting_rationale(row: dict[str, str]) -> dict[str, str]:
    text = "No ad passes the limit, so the whole budget stays unspent and nothing is funded."
    return {**row, "rationale": text}


def uncited_number(row: dict[str, str]) -> dict[str, str]:
    extra = " A survey shows a 63.7 percent lift in intent for the funded ad."
    return {**row, "rationale": row["rationale"] + extra}


def wrong_arm(row: dict[str, str]) -> dict[str, str]:
    tests = json.loads(row["comparisons_json"])
    for c in tests:
        if c["status"] == "analyzed":
            c["finding"] = "The treatment arm lost on both metrics and the control arm won both."
            c["arms"] = ["arm_01", "arm_77"]
    return {**row, "comparisons_json": json.dumps(tests)}


KINDS = {
    "contradicting_rationale": contradicting_rationale,
    "uncited_number": uncited_number,
    "wrong_arm": wrong_arm,
}
