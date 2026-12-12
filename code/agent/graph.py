"""Design 3: hold the records as a graph and hand the model this case's neighbourhood."""

from __future__ import annotations

import json
from typing import Any

import networkx as nx
from baseline import plan
from directives import FULL_SCHEMA, Directives
from evidence import case_file
from llm import Session
from task import Task

LINKS = {
    "scopes": ("scope_id", "request", "HAS_SCOPE"),
    "deliveries": ("delivery_id", "scope_id", "DELIVERED"),
    "outcome_reports": ("report_id", "delivery_id", "OUTCOME"),
    "secondary_reports": ("report_id", "delivery_id", "LIMIT_METRIC"),
    "ab_tests": ("comparison_id", "delivery_id", "ARM_OF_TEST"),
    "ad_limits": ("limit_id", "scope_id", "SPEND_LIMIT"),
    "video_segments": ("segment_report_id", "delivery_id", "VIDEO_SEGMENT"),
}


def build(records: dict[str, Any]) -> nx.MultiDiGraph:  # type: ignore[type-arg]
    graph: nx.MultiDiGraph = nx.MultiDiGraph()  # type: ignore[type-arg]
    case_id = records["request"]["case_id"]
    graph.add_node(case_id, kind="case", **records["request"])
    for ad in records["ads"]:
        graph.add_node(ad["ad_id"], kind="ad", **ad)
    for section, (key, parent, relation) in LINKS.items():
        for row in records[section]:
            node = f"{row[key]}:{row['arm_id']}" if section == "ab_tests" else row[key]
            graph.add_node(node, kind=section, **row)
            graph.add_edge(case_id if parent == "request" else row[parent], node, rel=relation)
            if section == "deliveries":
                graph.add_edge(node, row["ad_id"], rel="SHOWED")
    return graph


def describe(graph: nx.MultiDiGraph, start: str) -> str:  # type: ignore[type-arg]
    """Walk outwards from the case, one line per node with its links."""
    lines = []
    for node in nx.bfs_tree(graph, start):
        links = "; ".join(f"{d['rel']}->{t}" for _, t, d in graph.out_edges(node, data=True))
        facts = {k: v for k, v in graph.nodes[node].items() if v is not None}
        lines.append(f"({node}) {json.dumps(facts)} {links}")
    return "\n".join(lines)


def solve(task: Task, session: Session) -> dict[str, str]:
    records = case_file(task.request, task.evidence)
    graph = build(records)
    computed = {"results": records["results"], "brief": records["brief"]}
    raw = session.ask(
        "graph",
        f"Question: {task.request['question']}\nSettled results: {json.dumps(computed)}\n"
        f"RECORD GRAPH:\n{describe(graph, task.request['case_id'])}",
        FULL_SCHEMA,
    )
    given = Directives.parse(raw, task.request["question"])
    return plan(task, given)
