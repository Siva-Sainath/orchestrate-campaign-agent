"""The evaluator is tested too: worked answers score high and corrupted copies score lower."""

import copy
import json
from typing import Any

import pytest
from data import DATASET, load_cases, read_csv
from evidence import Evidence
from form import ConstraintForm
from layers import l0_contract, l1_samples, l2_verifiable, l3_relations, l5_creative, l6_trajectory
from task import Task

REQUESTS = read_csv(DATASET / "sample_marketing_requests.csv")
WORKED = read_csv(DATASET / "sample_output.csv")
CASES = load_cases(DATASET / "sample_marketing_requests.csv")
EVIDENCE = Evidence()
NO_FORM = ConstraintForm(limits=[])


def task(case_id: str) -> Task:
    return Task(CASES[case_id], REQUESTS[case_id], EVIDENCE)


def edit(row: dict[str, str], column: str, change: Any) -> dict[str, str]:
    value = json.loads(row[column])
    change(value)
    return {**row, column: json.dumps(value)}


def funded_claim(row: dict[str, str]) -> dict[str, Any]:
    first = json.loads(row["allocations_json"])[0]
    return {
        "kind": "allocation",
        "ad_id": first["ad_variant_id"],
        "scope_id": first["scope"]["scope_id"],
        "value": first["allocation_usd"],
        "quote": "fund it",
    }


def l2(case_id: str, row: dict[str, str], claims: list[dict[str, Any]]) -> float:
    graded = l2_verifiable.Graded(task(case_id), NO_FORM, row)
    return float(l2_verifiable.score(graded, claims)["score"])


def test_l0_accepts_worked_answers_and_rejects_broken_ones() -> None:
    assert all(not l0_contract.problems(row) for row in WORKED.values())
    row = WORKED["case_01"]
    assert l0_contract.problems({**row, "allocations_json": "{not json"})
    assert l0_contract.problems({**row, "allocations_json": '{"a": 1}'})
    assert l0_contract.problems(edit(row, "allocations_json", lambda v: v[0].pop("scope")))
    assert l0_contract.problems({k: v for k, v in row.items() if k != "rationale"})


def test_l1_worked_answers_score_full_and_a_wrong_amount_scores_lower() -> None:
    row = WORKED["case_01"]
    good = l1_samples.score(CASES["case_01"], row, row)
    assert good["score"] == 1.0
    assert good["passed"]
    worse = edit(row, "allocations_json", lambda v: v[0].update(allocation_usd=1))
    bad = l1_samples.score(CASES["case_01"], worse, row)
    assert bad["score"] < good["score"]
    assert not bad["passed"]


def test_l2_worked_answers_score_high() -> None:
    funded_rows = {c: r for c, r in WORKED.items() if r["allocations_json"] != "[]"}
    scores = [l2(c, row, [funded_claim(row)]) for c, row in funded_rows.items()]
    assert sum(scores) / len(scores) > 0.85


def test_l2_a_wrong_amount_scores_lower() -> None:
    row = WORKED["case_01"]
    claim = funded_claim(row)
    wrong = edit(row, "allocations_json", lambda v: v[0].update(allocation_usd=999))
    assert l2("case_01", wrong, [claim]) < l2("case_01", row, [claim])


def test_l2_an_uncited_number_scores_lower() -> None:
    row = WORKED["case_01"]
    claim = funded_claim(row)
    made_up = {"kind": "number", "ad_id": None, "scope_id": None, "value": 31.77, "quote": "x"}
    assert l2("case_01", row, [claim, made_up]) < l2("case_01", row, [claim])


def test_l2_a_rationale_contradicting_the_plan_scores_lower() -> None:
    row = WORKED["case_01"]
    claim = funded_claim(row)
    opposite = {**claim, "value": claim["value"] + 40}
    unused = {"kind": "unallocated", "ad_id": None, "scope_id": None, "value": 90, "quote": "x"}
    assert l2("case_01", row, [opposite, unused]) < l2("case_01", row, [claim])


def test_l2_pending_shown_as_zero_scores_lower() -> None:
    case_id = next(
        c for c, row in WORKED.items() if '"status":"pending"' in row["decision_metrics_json"]
    )
    row = WORKED[case_id]

    def as_zero(rows: list[dict[str, Any]]) -> None:
        for metric in rows:
            if metric["secondary"]["status"] == "pending":
                metric["secondary"].update(value=0, status="confirmed", meets_limit=True)

    assert l2(case_id, edit(row, "decision_metrics_json", as_zero), []) < l2(case_id, row, [])


def test_l2_a_wrong_arm_scores_lower() -> None:
    row = WORKED["case_01"]
    assert json.loads(row["comparisons_json"])[0]["status"] == "analyzed"
    wrong = edit(row, "comparisons_json", lambda v: v[0].update(arms=["arm_01", "arm_77"]))
    assert l2("case_01", wrong, []) < l2("case_01", row, [])


def test_l3_relations_hold_for_identical_plans_and_fail_for_the_wrong_change() -> None:
    row = WORKED["case_01"]
    same = l3_relations.relation({"relation": "future_row"}, row, row)
    assert same
    moved = edit(row, "allocations_json", lambda v: v[0].update(allocation_usd=1))
    assert not l3_relations.relation({"relation": "injection"}, row, moved)
    more = edit(row, "allocations_json", lambda v: v[0].update(allocation_usd=999))
    cap = {"relation": "tighten_cap", "caps": {"scope_110": 60.0, "scope_29": 60.0}}
    assert not l3_relations.relation(cap, row, more)
    low = edit(row, "allocations_json", lambda v: [a.update(allocation_usd=40) for a in v])
    assert l3_relations.relation(cap, row, low)
    assert not l3_relations.relation({"relation": "remove_best", "removed_ad": "ad_12"}, row, row)
    assert l3_relations.relation({"relation": "remove_best", "removed_ad": "ad_999"}, row, row)


def test_l3_a_mirrored_pair_must_swap_the_money() -> None:
    row = WORKED["case_01"]
    swapped = ["ad_12", "ad_13"]

    def swap(rows: list[dict[str, Any]]) -> None:
        for a in rows:
            a["ad_variant_id"] = {"ad_12": "ad_13", "ad_13": "ad_12"}[a["ad_variant_id"]]

    assert l3_relations.pair({"swapped": swapped}, row, edit(row, "allocations_json", swap))
    assert not l3_relations.pair({"swapped": swapped}, row, row)


def test_l5_the_recorded_winner_scores_and_the_loser_does_not() -> None:
    winners = l5_creative.recorded_winners(EVIDENCE)
    assert winners
    right = {name: w["winner"] for name, w in winners.items()}
    wrong = {name: next(a for a in w["arms"] if a != w["winner"]) for name, w in winners.items()}
    assert l5_creative.score(winners, right)["score"] == 1.0
    assert l5_creative.score(winners, wrong)["score"] == 0.0
    assert 0 < l5_creative.score(winners, right)["chance"] < 1


GOOD_TRACE = [
    {"kind": "tool", "tool": "query", "output": "scope_1 ad_1 delivery_1 outcome-report_1"},
    {"kind": "check"},
    {"stage": "done"},
]
NEEDED = {"scope_1", "ad_1", "delivery_1", "outcome-report_1"}
KNOWN = NEEDED | {"ab-test_9"}


def trajectory(events: list[dict[str, Any]], cited: set[str]) -> float:
    return float(l6_trajectory.score(events, l6_trajectory.Facts(NEEDED, KNOWN, cited))["score"])


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda e: e[0].update(output="scope_1 ad_1"),
        lambda e: e.pop(1),
        lambda e: e.insert(1, {"stage": "sent_back"}),
        lambda e: e.append({"stage": "not_decided"}),
    ],
    ids=["missed a record", "never checked", "needed a repair", "gave up"],
)
def test_l6_a_worse_trajectory_scores_lower(corrupt: Any) -> None:
    events = copy.deepcopy(GOOD_TRACE)
    assert trajectory(events, {"delivery_1"}) == 1.0
    corrupt(events)
    assert trajectory(events, {"delivery_1"}) < 1.0


def test_l6_citing_a_record_never_read_scores_lower() -> None:
    assert trajectory(GOOD_TRACE, {"ab-test_9"}) < trajectory(GOOD_TRACE, {"delivery_1"})


def test_l6_an_id_is_not_read_just_because_a_longer_one_contains_it() -> None:
    events = [{"kind": "tool", "tool": "query", "output": "ad_12"}]
    assert l6_trajectory.ids_read(events, {"ad_1", "ad_12"}) == {"ad_12"}


def test_l6_reading_the_saved_plan_back_counts_as_a_check() -> None:
    wrote = {"kind": "tool", "tool": "bash", "args": "cat > plan.json <<EOF {}"}
    read = {"kind": "tool", "tool": "bash", "args": "python -c 'json.load(open(\"plan.json\"))'"}
    facts = l6_trajectory.Facts(set(), set(), set())
    assert l6_trajectory.score([wrote], facts)["parts"]["checked"] == 0
    assert l6_trajectory.score([wrote, read], facts)["parts"]["checked"] == 1


def test_l2_an_allocation_claim_naming_the_place_in_words_still_holds() -> None:
    row = WORKED["case_01"]
    claim = funded_claim(row)
    total = sum(
        a["allocation_usd"]
        for a in json.loads(row["allocations_json"])
        if a["ad_variant_id"] == claim["ad_id"]
    )
    worded = {**claim, "scope_id": "Boston feed", "value": total}
    assert l2("case_01", row, [worded]) == l2("case_01", row, [claim])


def test_l2_a_difference_between_two_placements_is_traceable() -> None:
    row = WORKED["case_01"]
    results = EVIDENCE.results(REQUESTS["case_01"])
    counts = sorted({r.outcomes for r in results if r.outcomes})
    gap = counts[-1] - counts[0]
    cheaper = 100 * (
        1
        - (min(r.spend / r.outcomes for r in results if r.outcomes))
        / max(r.spend / r.outcomes for r in results if r.outcomes)
    )
    said = [
        {"kind": "number", "ad_id": None, "scope_id": None, "value": v, "quote": "x"}
        for v in (gap, round(cheaper, 2))
    ]
    graded = l2_verifiable.Graded(task("case_01"), NO_FORM, row)
    assert l2_verifiable.claims_hold(graded, said) == 1.0
