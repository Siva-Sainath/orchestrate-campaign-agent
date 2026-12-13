"""Compare models at rewording client questions without losing facts.

Evidence tool for the interview and the project report: not used to produce output.csv.
"""

from __future__ import annotations

import json
import re
import sys

import openai
from data import DATASET, ROOT, read_csv
from dotenv import load_dotenv
from score import held_out

from budget import Meter

CONFIGS = (
    ("gpt-6-luna", "low"),
    ("gpt-6-luna", "high"),
    ("gpt-6.1-terra", "low"),
    ("gpt-6.2-sol", "low"),
)
SEEDS = 12
MAX_OUTPUT_TOKENS = 3000
PROMPT = (
    "Rewrite this client request in a clearly different style and sentence order. Keep every "
    "number, name, place, date, constraint and instruction, and add none. Reply with the "
    "rewrite only.\n\n"
)
OUT = ROOT / "synthetic_data" / "paraphrases.jsonl"


def numbers(text: str) -> set[str]:
    return {n.rstrip(".") for n in re.findall(r"\d[\d.]*", text)}


def names(text: str) -> set[str]:
    """Capitalised words that do not start a sentence."""
    return set(re.findall(r"(?<=[a-z,;] )[A-Z][A-Za-z&-]+", text))


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z']+", text.lower()))


def judge(original: str, rewrite: str) -> dict[str, float]:
    shared = words(original) & words(rewrite)
    return {
        "numbers_kept": float(numbers(original) <= numbers(rewrite)),
        "no_new_numbers": float(numbers(rewrite) <= numbers(original)),
        "names_kept": float(all(n.lower() in rewrite.lower() for n in names(original))),
        "wording_changed": 1 - len(shared) / len(words(original) | words(rewrite)),
    }


def seeds() -> dict[str, str]:
    samples = read_csv(DATASET / "sample_output.csv")
    requests = read_csv(DATASET / "sample_marketing_requests.csv")
    tuning = sorted(set(samples) - held_out(samples))[:SEEDS]
    return {case_id: requests[case_id]["question"] for case_id in tuning}


def run_config(client: openai.OpenAI, model: str, effort: str) -> list[dict[str, object]]:
    meter = Meter("bakeoff", f"synth-{model}-{effort}")
    rows: list[dict[str, object]] = []
    for case_id, question in seeds().items():
        request = {
            "model": model,
            "input": PROMPT + question,
            "reasoning": {"effort": effort},
            "max_output_tokens": MAX_OUTPUT_TOKENS,
        }
        text = meter.create(client, request).output_text
        rows.append({"case_id": case_id, "model": model, "effort": effort, "text": text})
        rows[-1].update(judge(question, text) if text else {"empty": 1.0})
    keys = ("numbers_kept", "no_new_numbers", "names_kept", "wording_changed")
    means = {k: sum(float(str(r.get(k, 0))) for r in rows) / len(rows) for k in keys}
    summary = " ".join(f"{k}={v:.2f}" for k, v in means.items())
    print(f"{model:14} {effort:5} {summary} usd={meter.spent()[1]:.4f}")
    return rows


def main() -> int:
    load_dotenv(ROOT / "code" / ".env")
    client = openai.OpenAI(max_retries=2, timeout=90)
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w") as handle:
        for model, effort in CONFIGS:
            try:
                rows = run_config(client, model, effort)
            except openai.APIError as error:
                print(f"{model} {effort}: failed, {type(error).__name__}")
                continue
            handle.writelines(json.dumps(row) + "\n" for row in rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
