import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import graph
import pytest
from baseline import plan
from data import DATASET, load_cases, read_csv
from directives import Directives
from evidence import Evidence, case_file
from llm import Session, Trace
from run import guarded
from task import Task

AGENT = Path(__file__).resolve().parents[1] / "agent"
REQUESTS = DATASET / "sample_marketing_requests.csv"


def first_task() -> Task:
    cases = load_cases(REQUESTS)
    request = read_csv(REQUESTS)["case_01"]
    return Task(cases["case_01"], request, Evidence())


@pytest.mark.parametrize("path", sorted(AGENT.glob("*.py")), ids=lambda p: p.name)
def test_the_agent_never_reads_the_answer_key(path: Path) -> None:
    text = path.read_text()
    assert "sample_output" not in text
    assert "evaluation" not in text


def test_money_values_the_client_never_wrote_are_ignored() -> None:
    raw = {"value_per_outcome": [{"ad_id": "ad_1", "usd": 22}, {"ad_id": "ad_2", "usd": 999}]}
    assert Directives.parse(raw, "Each unit is worth $22.").value_per_outcome == {"ad_1": 22.0}


def test_records_after_the_cutoff_never_reach_the_model() -> None:
    task = first_task()
    records = case_file(task.request, task.evidence)
    for section in ("outcome_reports", "secondary_reports", "ab_tests", "ad_limits"):
        assert all(r["reported_on"] <= task.request["as_of"] for r in records[section])
    assert graph.build(records).number_of_nodes() > len(records["ads"])


def test_a_failing_design_falls_back_to_the_plain_plan(tmp_path: Path) -> None:
    def broken(_: Task, __: Session) -> dict[str, str]:
        raise ValueError("bad model output")

    trace = Trace(tmp_path / "trace.jsonl")
    session = Session(SimpleNamespace(), None, trace, "gpt-6-luna", "low", "case_01")  # type: ignore[arg-type]
    row: dict[str, Any] = guarded(first_task(), broken, session)
    assert row["case_id"] == "case_01"
    assert json.loads(trace.path.read_text())["stage"] == "fallback"


def test_one_block_is_chosen_by_what_it_would_buy_not_past_totals() -> None:
    requests = DATASET / "marketing_requests.csv"
    request = read_csv(requests)["case_477"]
    task = Task(load_cases(requests)["case_477"], request, Evidence())
    row = plan(task, Directives(max_bookings=1))
    funded = json.loads(row["allocations_json"])
    assert [(a["ad_variant_id"], a["allocation_usd"]) for a in funded] == [("ad_12", 116)]
