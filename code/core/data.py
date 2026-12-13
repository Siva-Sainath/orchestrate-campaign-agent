"""Read the dataset (read-only) and plan CSVs into the checker's types."""

from __future__ import annotations

import csv
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from rules import Case, Limit, Metric, Plan, Scope

ROOT = Path(__file__).resolve().parents[2]
DATASET = Path(os.environ.get("DATASET_DIR") or ROOT / "dataset")


def table(name: str, root: Path = DATASET) -> list[dict[str, Any]]:
    uri = f"file:{root / name}.sqlite?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(f"select * from {name}")]  # noqa: S608  # names are ours, never from a request


def read_csv(path: Path) -> dict[str, dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return {row["case_id"]: row for row in csv.DictReader(handle)}


def cents(value: Any) -> int:
    return round(float(value) * 100)


def _source_dates(root: Path) -> dict[str, str | None]:
    dates: dict[str, str | None] = {}
    reported = [
        ("outcome_reports", "report_id"),
        ("secondary_reports", "report_id"),
        ("ad_limits", "limit_id"),
        ("video_segment_metrics", "segment_report_id"),
        ("ab_tests", "comparison_id"),
    ]
    for name, key in reported:
        for row in table(name, root):
            previous = dates.get(row[key]) or ""
            dates[row[key]] = max(previous, row["reported_on"])
    for row in table("delivery_report", root):
        dates[row["delivery_id"]] = row["delivery_date"]
    for row in table("case_scopes", root):
        dates[row["scope_id"]] = None
    for row in table("ads", root):
        dates[row["ad_id"]] = None
    return dates


def load_cases(requests: Path, root: Path = DATASET) -> dict[str, Case]:
    limits: dict[str, dict[str, list[Limit]]] = {}
    for row in table("ad_limits", root):
        limit = Limit(
            cents(row["max_spend_usd"]),
            row["remaining_capacity"],
            row["reported_on"],
            row["effective_on"],
        )
        limits.setdefault(row["scope_id"], {}).setdefault(row["ad_id"], []).append(limit)
    scopes: dict[str, dict[str, Scope]] = {}
    for row in table("case_scopes", root):
        cap = None if row["max_spend_usd"] is None else cents(row["max_spend_usd"])
        by_ad = {ad: tuple(v) for ad, v in limits.get(row["scope_id"], {}).items()}
        scope = Scope(row["eligible"] == 1, cap, by_ad)
        scopes.setdefault(row["case_id"], {})[row["scope_id"]] = scope
    ads: dict[str, set[str]] = {}
    for row in table("ads", root):
        if row["ad_source"] == "campaign":
            ads.setdefault(row["campaign_id"], set()).add(row["ad_id"])
    dates = _source_dates(root)
    return {
        case_id: Case(
            cents(r["budget_usd"]),
            r["as_of"],
            scopes.get(case_id, {}),
            frozenset(ads.get(r["campaign_id"], ())),
            {**dates, case_id: None},
        )
        for case_id, r in read_csv(requests).items()
    }


def parse_plan(row: dict[str, str]) -> Plan:
    allocations = tuple(
        (a["ad_variant_id"], a["scope"]["scope_id"], cents(a["allocation_usd"]))
        for a in json.loads(row["allocations_json"])
    )
    metrics = tuple(
        Metric(
            m["ad_variant_id"],
            m["scope"]["scope_id"],
            s["value"],
            s["operator"],
            s["limit"],
            s["meets_limit"],
        )
        for m in json.loads(row["decision_metrics_json"])
        if (s := m.get("secondary"))
    )
    sources = tuple(e["source_id"] for e in json.loads(row["evidence_refs_json"]))
    return Plan(allocations, cents(row["unallocated_budget_usd"]), metrics, sources)
