"""Turn failures on the tuning cases into general lessons the agent can retrieve.

python3 evaluator.py RUN.csv
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import openai
from bench import score_all, total
from data import DATASET, ROOT, read_csv
from dotenv import load_dotenv

from budget import Meter
from case_memory import LESSONS

MODEL = "gpt-6-luna"
FAILED_BELOW = 95
MAX_FAILURES = 6
KEYS = ("allocations_json", "unallocated_budget_usd", "rationale")
SCHEMA = {
    "type": "object",
    "properties": {
        "lessons": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "trigger": {"type": "string"},
                    "lesson": {"type": "string"},
                    "from_cases": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["trigger", "lesson", "from_cases"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["lessons"],
    "additionalProperties": False,
}


def main() -> int:
    load_dotenv(ROOT / "code" / ".env")
    tuning = read_csv(ROOT / "synthetic_data" / "dev_requests.csv")
    plans = read_csv(Path(sys.argv[1]))
    marks = score_all(plans)
    want = read_csv(DATASET / "sample_output.csv")
    failed = sorted(
        (c for c in tuning if c in plans and total(marks[c]) < FAILED_BELOW),
        key=lambda c: total(marks[c]),
    )[:MAX_FAILURES]
    cases = [
        {
            "case_id": c,
            "question": tuning[c]["question"],
            "got": {k: plans[c][k] for k in KEYS},
            "expected": {k: want[c][k] for k in KEYS},
        }
        for c in failed
    ]
    request = {
        "model": MODEL,
        "input": "An ad budget agent failed these cases. State at most four general lessons that "
        "would prevent the root causes on other cases. A lesson names a pattern and what to do. "
        "No ids, amounts, brands or dates.\n" + json.dumps(cases),
        "text": {
            "format": {"type": "json_schema", "name": "lessons", "strict": True, "schema": SCHEMA}
        },
        "max_output_tokens": 2500,
        "store": False,
    }
    reply = Meter("bakeoff", "lessons").create(openai.OpenAI(max_retries=3), request)
    lessons = json.loads(reply.output_text)["lessons"]
    for lesson in lessons:
        lesson["from_campaigns"] = sorted(
            {tuning[c]["campaign_id"] for c in lesson["from_cases"] if c in tuning}
        )
    LESSONS.parent.mkdir(exist_ok=True)
    LESSONS.write_text("".join(json.dumps(x) + "\n" for x in lessons))
    for lesson in lessons:
        print("-", lesson["lesson"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
