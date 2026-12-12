from pathlib import Path
from unittest import mock

import pytest
from data import DATASET, load_cases, read_csv
from evidence import Evidence, case_file
from form import ConstraintForm, FormLimit, check_quotes, fill, merge
from llm import Session
from task import Task
from verify import verify

AGENT = Path(__file__).resolve().parents[1] / "agent"
REQUESTS = DATASET / "sample_marketing_requests.csv"


def first_task() -> Task:
    cases = load_cases(REQUESTS)
    return Task(cases["case_01"], read_csv(REQUESTS)["case_01"], Evidence())


@pytest.mark.parametrize("path", sorted(AGENT.glob("*.py")), ids=lambda p: p.name)
def test_the_agent_never_reads_the_answer_key(path: Path) -> None:
    text = path.read_text()
    assert "sample_output" not in text
    assert "evaluation" not in text


def test_records_after_the_cutoff_never_reach_the_model() -> None:
    task = first_task()
    records = case_file(task.request, task.evidence)
    for section in ("outcome_reports", "secondary_reports", "ab_tests", "ad_limits"):
        assert all(r["reported_on"] <= task.request["as_of"] for r in records[section])


def limit(kind: str, amount: float | None, **over: object) -> FormLimit:
    values: dict[str, object] = {
        "kind": kind,
        "amount": amount,
        "ad_ids": [],
        "scope_ids": [],
        "source": "question",
        "quote": "a shared cap of $100",
    }
    return FormLimit.model_validate({**values, **over})


def test_two_readings_keep_the_stricter_value_and_log_it() -> None:
    first = ConstraintForm(limits=[limit("shared_cap", 100), limit("block_price", 50)])
    second = ConstraintForm(limits=[limit("shared_cap", 90), limit("block_price", 60)])
    merged = merge([first, second])
    assert {x.kind: x.amount for x in merged.limits} == {"shared_cap": 90, "block_price": 60}
    assert len(merged.notes) == 2


def test_a_limit_found_once_is_kept() -> None:
    merged = merge([ConstraintForm(limits=[limit("shared_cap", 100)]), ConstraintForm(limits=[])])
    assert len(merged.limits) == 1
    assert merged.notes


def test_a_limit_whose_quote_is_not_in_the_text_is_dropped_and_logged() -> None:
    texts = {"question": "Keep a shared cap of $100 overall.", "brief": "", "limit_note": ""}
    real = limit("shared_cap", 100, quote="a shared  cap of $100")
    made_up = limit("shared_cap", 10, quote="never spend over $10")
    ghost = limit("placement_cap", 5, quote="shared cap", ad_ids=["ad_999999"])
    form, notes = check_quotes(ConstraintForm(limits=[real, made_up, ghost]), texts, {"ad_1"})
    assert [x.amount for x in form.limits] == [100]
    assert len(notes) == 2


def funded_plan(task: Task, usd: float) -> dict[str, object]:
    best = next(r for r in task.evidence.results(task.request) if r.secondary is not None)
    return {
        "allocations": [
            {"ad_variant_id": best.ad, "scope": {"scope_id": best.scope}, "allocation_usd": usd}
        ],
        "unallocated_budget_usd": float(task.request["budget_usd"]) - usd,
        "decision_metrics": [],
        "comparisons": [],
        "creative_recommendations": [],
        "evidence": [],
        "rationale": "x",
    }


def test_verify_holds_a_plan_to_a_stated_shared_cap_and_block_price() -> None:
    task = first_task()
    plan = funded_plan(task, 40)
    clean = verify(task, ConstraintForm(limits=[]), plan)
    assert not [v for v in clean if v.startswith("stated")]
    shared = ConstraintForm(limits=[limit("shared_cap", 30)])
    assert any("shared cap" in v for v in verify(task, shared, plan))
    block = ConstraintForm(limits=[limit("block_price", 55)])
    assert any("block" in v for v in verify(task, block, plan))
    count = ConstraintForm(limits=[limit("max_placements", 0)])
    assert any("placements" in v for v in verify(task, count, plan))


def test_an_exclusion_that_names_nothing_does_not_exclude_everything() -> None:
    texts = {"question": "Boston is closed for this buy.", "brief": "", "limit_note": ""}
    vague = limit("exclude", None, quote="Boston is closed")
    form, notes = check_quotes(ConstraintForm(limits=[vague]), texts, set())
    assert form.limits == []
    assert "names no" in notes[0]


def test_the_reader_is_told_where_each_scope_is_so_it_can_name_it() -> None:
    asked: list[str] = []

    def ask(_stage: str, prompt: str, _schema: object) -> dict[str, object]:
        asked.append(prompt)
        return {"limits": []}

    session = Session(None, None, None, "m", "low", "case_04")  # type: ignore[arg-type]
    request = read_csv(REQUESTS)["case_04"]
    with mock.patch.object(Session, "ask", side_effect=ask, autospec=False):
        fill(session, case_file(request, Evidence()))
    assert len(asked) == 2
    assert all("Boston" in p.split("Texts:")[0] for p in asked)
