"""The agent's tools: a read-only query over one case's records, cut off at its date."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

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


def load_tables(db: sqlite3.Connection, records: dict[str, Any]) -> None:
    """One table per record section that has rows."""
    for name in TABLES:
        rows = records[name]
        if not rows:
            continue
        columns = list(rows[0])
        db.execute(f"create table {name} ({', '.join(columns)})")
        marks = ", ".join("?" * len(columns))
        # Table and column names come from our own constants and schema, never from a request.
        db.executemany(
            f"insert into {name} values ({marks})",  # noqa: S608
            [[r[c] for c in columns] for r in rows],
        )
    db.commit()


class CaseDatabase:
    def __init__(self, records: dict[str, Any]) -> None:
        self.records = records
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        load_tables(self.db, records)
        self.db.set_authorizer(
            lambda action, *_: sqlite3.SQLITE_OK if action in READ_ONLY else sqlite3.SQLITE_DENY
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
