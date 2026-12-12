"""Retrieve solved cases that resemble a request, and lessons from past failures."""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from data import DATASET, read_csv, table

from budget import Meter

HERE = Path(__file__).resolve().parent
INDEX = HERE / "memory" / "case_index.json"
LESSONS = HERE / "memory" / "lessons.jsonl"
EMBED_MODEL = "text-embedding-3-small"
WEIGHTS = {"meaning": 0.5, "words": 0.2, "shape": 0.3}
SHAPE_PARTS = 3
SHORT_WORD = 3
LESSONS_PER_CASE = 4


def words(text: str) -> Counter[str]:
    cleaned = "".join(c.lower() if c.isalpha() else " " for c in text)
    return Counter(w for w in cleaned.split() if len(w) > SHORT_WORD)


def _overlap(a: Counter[str], b: Counter[str], rarity: dict[str, float]) -> float:
    shared: float = sum(rarity.get(w, 1.0) for w in a.keys() & b.keys())
    size = sum(rarity.get(w, 1.0) for w in a.keys() | b.keys())
    return float(shared / size) if size else 0.0


def modalities() -> dict[str, set[str]]:
    """Which kinds of evidence each case has: video, image, text only, test, limits."""
    ads = {r["ad_id"]: r["media_path"] or "" for r in table("ads")}
    scopes = {r["scope_id"]: r["case_id"] for r in table("case_scopes")}
    found: dict[str, set[str]] = {c: set() for c in scopes.values()}
    tested = {r["delivery_id"] for r in table("ab_tests")}
    for run in table("delivery_report"):
        kinds = found.get(scopes.get(run["scope_id"], ""), set())
        media = ads.get(run["ad_id"], "")
        kinds.add("video" if media.endswith(".mp4") else "image" if media else "text")
        if run["delivery_id"] in tested:
            kinds.add("ab_test")
    for limit in table("ad_limits"):
        found.get(scopes.get(limit["scope_id"], ""), set()).add("ad_limit")
    return found


def _shape(a: dict[str, Any], b: dict[str, Any]) -> float:
    same = sum(a[k] == b[k] for k in ("objective", "operator"))
    union = set(a["kinds"]) | set(b["kinds"])
    shared = len(set(a["kinds"]) & set(b["kinds"])) / len(union) if union else 1.0
    return float(same + shared) / SHAPE_PARTS


def signature(request: dict[str, str], kinds: dict[str, set[str]]) -> dict[str, Any]:
    return {
        "case_id": request["case_id"],
        "campaign_id": request["campaign_id"],
        "objective": request["objective"],
        "operator": request["secondary_operator"],
        "kinds": sorted(kinds.get(request["case_id"], set())),
        "question": request["question"],
    }


@dataclass
class CaseMemory:
    entries: list[dict[str, Any]]
    kinds: dict[str, set[str]]
    client: Any
    meter: Meter

    @classmethod
    def load(cls, client: Any, meter: Meter) -> CaseMemory:
        kinds = modalities()
        if INDEX.exists():
            return cls(json.loads(INDEX.read_text()), kinds, client, meter)
        requests = read_csv(DATASET / "sample_marketing_requests.csv")
        plans = read_csv(DATASET / "sample_output.csv")
        entries = [{**signature(r, kinds), "plan": plans[c]} for c, r in requests.items()]
        vectors = meter.embed(client, EMBED_MODEL, [e["question"] for e in entries])
        for entry, vector in zip(entries, vectors, strict=True):
            entry["vector"] = vector
        INDEX.parent.mkdir(exist_ok=True)
        INDEX.write_text(json.dumps(entries))
        return cls(entries, kinds, client, meter)

    def similar(
        self, request: dict[str, str], k: int = 3, *, other_campaigns_only: bool = False
    ) -> list[dict[str, Any]]:
        """Never returns the request's own case."""
        target = signature(request, self.kinds)
        pool = [
            e
            for e in self.entries
            if e["case_id"] != target["case_id"]
            and not (other_campaigns_only and e["campaign_id"] == target["campaign_id"])
        ]
        vector = self.meter.embed(self.client, EMBED_MODEL, [target["question"]])[0]
        bags = [words(e["question"]) for e in pool]
        counts = Counter(w for bag in bags for w in bag)
        rarity = {w: math.log(1 + len(pool) / n) for w, n in counts.items()}
        mine = words(target["question"])
        scored = [
            (
                WEIGHTS["meaning"] * math.sumprod(vector, entry["vector"])
                + WEIGHTS["words"] * _overlap(mine, bag, rarity)
                + WEIGHTS["shape"] * _shape(target, entry),
                entry["case_id"],
                entry,
            )
            for entry, bag in zip(pool, bags, strict=True)
        ]
        return [entry for _, _, entry in sorted(scored, reverse=True)[:k]]


def exemplar_block(entries: list[dict[str, Any]]) -> str:
    keys = ("allocations_json", "unallocated_budget_usd", "comparisons_json", "rationale")
    blocks = [
        json.dumps({"question": e["question"], **{k: e["plan"][k] for k in keys}}) for e in entries
    ]
    return "".join(f"<reasoning_exemplar>{b}</reasoning_exemplar>\n" for b in blocks)


def lessons_for(
    request: dict[str, str], path: Path = LESSONS, *, other_campaigns_only: bool = False
) -> list[str]:
    """Lessons learned on other cases, most word overlap with this question first."""
    if not path.exists():
        return []
    mine = words(request["question"])
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    usable = [
        r
        for r in rows
        if request["case_id"] not in r["from_cases"]
        and not (other_campaigns_only and request["campaign_id"] in r["from_campaigns"])
    ]
    usable.sort(key=lambda r: -len(mine.keys() & words(r["trigger"] + " " + r["lesson"]).keys()))
    return [r["lesson"] for r in usable[:LESSONS_PER_CASE]]
