"""Can the model tell which of two tested ads drew more clicks, from the creatives alone?

Evidence tool for the interview and the project report: not used to produce output.csv.

The answer key is the recorded randomized A/B results, which the model never sees.

python3 evaluation/backtest.py
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import openai
from data import ROOT, table
from dotenv import load_dotenv
from media import CACHE as MEDIA

from budget import Meter

MODEL = "gpt-6-luna"
CLEAR_GAP = 1.96


def _schema(ads: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"winner": {"type": "string", "enum": ads}, "why": {"type": "string"}},
        "required": ["winner", "why"],
        "additionalProperties": False,
    }


def comparisons() -> list[dict[str, Any]]:
    runs = {r["delivery_id"]: r for r in table("delivery_report")}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in table("ab_tests"):
        groups[row["comparison_id"]].append(row)
    found = []
    for name, arms in groups.items():
        if "random" not in " ".join(a["assignment_method"] for a in arms).lower():
            continue
        rates = []
        for arm in arms:
            run = runs[arm["delivery_id"]]
            rates.append((run["clicks"] / run["impressions"], run["impressions"], run["ad_id"]))
        if len({ad for _, _, ad in rates}) < len(arms):
            continue
        rates.sort(reverse=True)
        (p1, n1, best), (p2, n2, _) = rates[0], rates[1]
        pooled = (p1 * n1 + p2 * n2) / (n1 + n2)
        spread = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
        found.append(
            {
                "id": name,
                "winner": best,
                "clear": spread > 0 and (p1 - p2) / spread > CLEAR_GAP,
                "ads": sorted(
                    (ad for _, _, ad in rates),
                    key=lambda ad: hashlib.sha256(f"{name}{ad}".encode()).hexdigest(),
                ),
            }
        )
    return found


def main() -> int:
    load_dotenv(ROOT / "code" / ".env")
    client = openai.OpenAI(max_retries=3, timeout=90)
    meter = Meter("bakeoff", "advice-backtest")
    notes = json.loads(MEDIA.read_text())
    ads = {a["ad_id"]: a for a in table("ads")}

    def predict(item: dict[str, Any]) -> str:
        shown = [
            {
                "ad_id": ad,
                "copy": ads[ad]["ad_copy"],
                "button": ads[ad]["cta"],
                "creative": notes.get(ad, {}).get("seen", "not available"),
            }
            for ad in item["ads"]
        ]
        request = {
            "model": MODEL,
            "input": "These ads ran against each other with randomly assigned audiences. Which "
            "one had the higher click-through rate? Answer with its ad_id.\n" + json.dumps(shown),
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "pick",
                    "strict": True,
                    "schema": _schema(item["ads"]),
                }
            },
            "reasoning": {"effort": "low"},
            "max_output_tokens": 1200,
            "store": False,
        }
        return str(json.loads(meter.create(client, request).output_text)["winner"])

    items = comparisons()
    with ThreadPoolExecutor(5) as pool:
        picks = list(pool.map(predict, items))
    hits = [p == i["winner"] for p, i in zip(picks, items, strict=True)]
    valid = sum(p in i["ads"] for p, i in zip(picks, items, strict=True))
    print(f"answers naming one of the shown ads: {valid}/{len(items)}")
    for label, chosen in (("all", items), ("clear gap", [i for i in items if i["clear"]])):
        right = sum(h for h, i in zip(hits, items, strict=True) if i in chosen)
        chance = sum(1 / len(i["ads"]) for i in chosen)
        print(f"{label:10} right {right}/{len(chosen)}, random guessing about {chance:.0f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
