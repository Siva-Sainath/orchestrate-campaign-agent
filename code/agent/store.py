"""The case as a graph in Neo4j. One case at a time: the database is emptied before each load.

The password lives in a mode-600 env file outside the repository (NEO4J_ENV_FILE).
"""

from __future__ import annotations

import fcntl
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from neo4j import READ_ACCESS, Driver, GraphDatabase, unit_of_work
from neo4j.exceptions import Neo4jError

MAX_ROWS = 60
TIMEOUT_SECONDS = 10
ENV_FILE = Path.home() / "orchestrate-neo4j" / ".env"
URI = "bolt://127.0.0.1:7687"
LOCK_FILE = ENV_FILE.with_name("lock")
NODES = {
    "Ad": ("ads", "ad_id"),
    "Placement": ("scopes", "scope_id"),
    "Delivery": ("deliveries", "delivery_id"),
    "OutcomeReport": ("outcome_reports", "report_id"),
    "SecondaryReport": ("secondary_reports", "report_id"),
    "Limit": ("ad_limits", "limit_id"),
    "TestArm": ("ab_tests", "comparison_id"),
    "Segment": ("video_segments", "segment_report_id"),
}
LINKS = (
    ("Case", "case_id", "HAS_PLACEMENT", "Placement", "case_id"),
    ("Placement", "scope_id", "DELIVERED", "Delivery", "scope_id"),
    ("Delivery", "ad_id", "SHOWED", "Ad", "ad_id"),
    ("Delivery", "delivery_id", "OUTCOME", "OutcomeReport", "delivery_id"),
    ("Delivery", "delivery_id", "SECONDARY", "SecondaryReport", "delivery_id"),
    ("Delivery", "delivery_id", "ARM_OF", "TestArm", "delivery_id"),
    ("Delivery", "delivery_id", "SEGMENT", "Segment", "delivery_id"),
    ("Limit", "scope_id", "ON", "Placement", "scope_id"),
    ("Limit", "ad_id", "LIMITS", "Ad", "ad_id"),
    ("Ad", "ad_id", "HAS_ELEMENT", "Element", "ad_id"),
)
SCHEMA_HINT = (
    "Graph of one case. Labels and key properties: "
    + "; ".join(f"{label}({key})" for label, (_, key) in NODES.items())
    + "; Case(case_id, question, budget_usd, as_of); Element(ad_id, element, detail, reference); "
    "Constraint(kind, amount, ad_ids, scope_ids, quote); Issue(text). Relationships: "
    + ", ".join(f"(:{a})-[:{r}]->(:{b})" for a, _, r, b, _ in LINKS)
)


def password() -> str:
    found = dotenv_values(os.environ.get("NEO4J_ENV_FILE") or ENV_FILE).get("NEO4J_AUTH")
    if not found:
        raise RuntimeError("no Neo4j password: set NEO4J_ENV_FILE to a mode-600 file")
    return found.split("/", 1)[1]


def _flat(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if v is not None}


@contextmanager
def exclusive() -> Iterator[None]:
    """The database holds one case, so whoever loads it holds this lock across processes."""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_FILE.open("w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


class Store:
    def __init__(self, uri: str = URI) -> None:
        self.driver: Driver = GraphDatabase.driver(uri, auth=("neo4j", password()))
        self.driver.verify_connectivity()

    def close(self) -> None:
        self.driver.close()

    def _write(self, cypher: str, **params: Any) -> None:
        self.driver.execute_query(cypher, parameters_=params)

    def add(self, label: str, rows: list[dict[str, Any]]) -> None:
        # Labels and keys are our own constants; row values go as parameters.
        self._write(
            f"UNWIND $rows AS r CREATE (n:{label}) SET n = r", rows=[_flat(r) for r in rows]
        )

    def link(self, spec: tuple[str, str, str, str, str]) -> None:
        a, key, relation, b, other = spec
        self._write(
            f"MATCH (a:{a}), (b:{b}) WHERE a.{key} = b.{other} CREATE (a)-[:{relation}]->(b)"
        )

    def load(self, records: dict[str, Any]) -> None:
        self._write("MATCH (n) DETACH DELETE n")
        case_id = records["request"]["case_id"]
        self.add("Case", [records["request"]])
        for label, (section, _) in NODES.items():
            rows = records[section]
            if label == "Placement":
                rows = [{**r, "case_id": case_id} for r in rows]
            self.add(label, rows)
        for spec in LINKS:
            if spec[3] != "Element":
                self.link(spec)

    def add_elements(self, notes: dict[str, Any]) -> None:
        rows = [
            {"ad_id": ad, **element} for ad, seen in notes.items() for element in seen["elements"]
        ]
        self.add("Element", rows)
        self.link(LINKS[-1])

    def query(self, cypher: str) -> str:
        """A read-only transaction: the server refuses any write."""
        try:
            with self.driver.session(default_access_mode=READ_ACCESS) as session:
                work = unit_of_work(timeout=TIMEOUT_SECONDS)(
                    lambda tx: tx.run(cypher).fetch(MAX_ROWS + 1)
                )
                rows = session.execute_read(work)
        except Neo4jError as error:
            return f"query rejected: {error.message}"
        more = " (truncated, narrow the query)" if len(rows) > MAX_ROWS else ""
        return json.dumps([dict(r) for r in rows[:MAX_ROWS]], default=_plain) + more


def _plain(value: Any) -> Any:
    return dict(value) if hasattr(value, "items") else str(value)
