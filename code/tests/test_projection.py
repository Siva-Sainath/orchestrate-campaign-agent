"""project_outcomes: a forecast is computed by code, rounded down, and labelled projected (F16)."""

import json
from math import floor

from data import DATASET, load_cases, read_csv
from evidence import Evidence
from form import ConstraintForm, FormLimit
from metrics import metric_rows, projection
from task import Task
from tools import Toolbox

REQUESTS = DATASET / "marketing_requests.csv"


def task_for(case_id: str) -> Task:
    cases = load_cases(REQUESTS)
    return Task(cases[case_id], read_csv(REQUESTS)[case_id], Evidence())


def block(ad: str, scope: str, amount: float) -> FormLimit:
    return FormLimit(
        kind="block_price", amount=amount, ad_ids=[ad], scope_ids=[scope], source="limit_note",
        quote="q", subject="", cleared_top_fraction=None,
    )  # fmt: skip


def test_projection_uses_the_block_price_and_rounds_down() -> None:
    task = task_for("case_197")
    result = task.evidence.results(task.request)[0]
    form = ConstraintForm(limits=[block(result.ad, result.scope, 69.0)])
    got = projection(task, form, result)
    assert got is not None
    assert result.outcomes is not None
    assert got["price_usd"] == 69.0
    assert got["projected_outcomes"] == floor(69 * result.outcomes / result.spend)


def test_without_a_block_price_the_whole_budget_is_the_price() -> None:
    task = task_for("case_470")
    result = task.evidence.results(task.request)[0]
    got = projection(task, ConstraintForm(limits=[]), result)
    assert got is not None
    assert got["price_usd"] == float(task.request["budget_usd"])


def test_rows_say_projected_only_for_pairs_the_agent_projected() -> None:
    task = task_for("case_470")
    form = ConstraintForm(limits=[])
    first = task.evidence.results(task.request)[0]
    plain = metric_rows(task, form)
    assert all(r["primary"]["status"] == "confirmed" for r in plain)
    rows = metric_rows(task, form, {(first.ad, first.scope)})
    status = {r["ad_variant_id"]: r["primary"]["status"] for r in rows}
    assert status[first.ad] == "projected"
    assert [s for ad, s in status.items() if ad != first.ad] == [
        "confirmed" for ad in status if ad != first.ad
    ]


def test_the_tool_records_the_projection_and_refuses_an_unknown_pair() -> None:
    box = Toolbox(task_for("case_470"), ConstraintForm(limits=[]))
    first = box.task.evidence.results(box.task.request)[0]
    out = json.loads(box.run("project_outcomes", {"ad_id": first.ad, "scope_id": first.scope}))
    assert out["projected_outcomes"] >= 0
    assert (first.ad, first.scope) in box.projected
    bad = json.loads(box.run("project_outcomes", {"ad_id": "ad_none", "scope_id": "scope_none"}))
    assert bad["code"] == "no_projection"
