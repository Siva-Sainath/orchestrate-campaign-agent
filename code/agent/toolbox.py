"""The agent's tools: a read-only query over one case's records, cut off at its date."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from evidence import Evidence, case_file
from media import DEFAULT_MODEL, cache_for

MAX_ROWS = 60
MAX_STEPS_PER_QUERY = 2_000_000
TABLES = (
    "scopes",
    "ads",
    "deliveries",
    "outcome_reports",
    "secondary_reports",
    "ab_tests",
    "ad_limits",
    "video_segments",
)
READ_ONLY = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}


class CaseDatabase:
    def __init__(self, request: dict[str, str], evidence: Evidence) -> None:
        self.records = case_file(request, evidence)
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        for name in TABLES:
            self._load(name, self.records[name])
        self.db.set_authorizer(
            lambda action, *_: sqlite3.SQLITE_OK if action in READ_ONLY else sqlite3.SQLITE_DENY
        )

    def _load(self, name: str, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        columns = list(rows[0])
        self.db.execute(f"create table {name} ({', '.join(columns)})")
        marks = ", ".join("?" * len(columns))
        # Table and column names come from our own constants and schema, never from a request.
        self.db.executemany(
            f"insert into {name} values ({marks})",  # noqa: S608
            [[r[c] for c in columns] for r in rows],
        )

    def schema(self) -> str:
        lines = [f"{n}({', '.join(self.records[n][0])})" for n in TABLES if self.records[n]]
        empty = [n for n in TABLES if not self.records[n]]
        return "\n".join(lines) + (f"\nNo rows: {', '.join(empty)}" if empty else "")

    def query(self, sql: str) -> str:
        budget = iter(range(MAX_STEPS_PER_QUERY // 1000))
        self.db.set_progress_handler(lambda: int(next(budget, None) is None), 1000)
        try:
            cursor = self.db.execute(sql)
            rows = cursor.fetchmany(MAX_ROWS + 1)
        except (sqlite3.Error, sqlite3.Warning) as error:
            return f"query rejected: {error}"
        names = [d[0] for d in cursor.description or []]
        more = " (truncated, narrow the query)" if len(rows) > MAX_ROWS else ""
        return json.dumps([dict(zip(names, r, strict=True)) for r in rows[:MAX_ROWS]]) + more

    def media(self, ad_id: str, cache: Path | None = None) -> str:
        if ad_id not in {a["ad_id"] for a in self.records["ads"]}:
            return "that ad is not part of this case"
        cache = cache or cache_for(os.environ.get("VISION_MODEL", DEFAULT_MODEL))
        notes = json.loads(cache.read_text()) if cache.exists() else {}
        return json.dumps(notes.get(ad_id, "no description available for this creative"))
