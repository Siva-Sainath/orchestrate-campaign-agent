"""read_peer gives the agent a peer ad as evidence, never as something to fund."""

import json
from copy import deepcopy

from data import DATASET, load_cases, read_csv
from evidence import Evidence, record_ids
from form import ConstraintForm
from task import Task
from tools import Toolbox

REQUESTS = DATASET / "marketing_requests.csv"


def box_for(case_id: str, **over: str) -> Toolbox:
    cases = load_cases(REQUESTS)
    request = {**read_csv(REQUESTS)[case_id], **over}
    return Toolbox(Task(cases[case_id], request, Evidence()), ConstraintForm(limits=[]))


def test_a_peer_brand_returns_its_ad_with_facts_computed_by_code() -> None:
    box = box_for("case_331")
    out = json.loads(box.run("read_peer", {"brand": "meesho"}))
    ids = {p["ad"]["ad_id"] for p in out["peers"]}
    assert ids
    assert all(p["ad"]["ad_source"] == "peer" for p in out["peers"])
    facts = out["peers"][0]["facts_by_code"]
    assert facts["client_success_event"] == box.records["request"]["success_event"]
    assert "peer_reports_the_client_success_event" in facts


def test_peer_ids_become_citable_only_after_the_tool_returned_them() -> None:
    box = box_for("case_331")
    before = record_ids(box.records)
    out = json.loads(box.run("read_peer", {"brand": "meesho"}))
    ad = out["peers"][0]["ad"]["ad_id"]
    assert ad not in before
    assert ad in record_ids(box.records)


def test_an_unknown_brand_lists_the_peers_and_adds_nothing() -> None:
    box = box_for("case_331")
    snapshot = deepcopy(box.records)
    out = json.loads(box.run("read_peer", {"brand": "no such brand"}))
    assert all("ad" not in p for p in out["peers"])
    assert record_ids(box.records) == record_ids(snapshot)


def test_peer_records_after_the_cutoff_are_not_returned() -> None:
    box = box_for("case_331", as_of="2000-01-01")
    out = json.loads(box.run("read_peer", {"brand": "meesho"}))
    for peer in out["peers"]:
        assert peer["deliveries"] == []
        assert peer["outcome_reports"] == []


def test_a_peer_cannot_be_funded() -> None:
    box = box_for("case_331")
    peers = {a["ad_id"] for a in box.task.evidence.ads.values() if a["ad_source"] == "peer"}
    assert not peers & {r.ad for r in box.task.evidence.results(box.task.request)}
