"""The driver joins the layers; a run graded with a silent model still produces every column."""

import argparse
import json
from pathlib import Path
from typing import Any

import evaluate
import pytest
from data import DATASET, read_csv
from evidence import Evidence, case_file
from layers import l2_verifiable
from plan import write


def test_a_run_of_worked_answers_is_graded_on_every_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-key")
    monkeypatch.setattr(evaluate, "OUT", tmp_path)
    monkeypatch.setattr(l2_verifiable, "claims", lambda *_: [])
    worked = read_csv(DATASET / "sample_output.csv")
    run = tmp_path / "run.csv"
    write({"case_01": worked["case_01"]}, run)
    events = [
        {"case": "case_01", "stage": "tool", "kind": "tool", "tool": "query", "output": "ad_12"},
        {"case": "case_01", "stage": "done", "wall_seconds": 2.0, "form": {"limits": []}},
    ]
    run.with_suffix(".trace.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    requests = DATASET / "sample_marketing_requests.csv"
    args = argparse.Namespace(
        run=run, requests=requests, dataset=DATASET, name="t", judge=False, experiment="eval"
    )
    grader = evaluate.Grader(args)
    found: dict[str, Any] = {"case_01": grader.grade("case_01", read_csv(run)["case_01"])}
    grader.publish(found)
    result = evaluate.summary(found)
    assert result["l1_passed"] == 1
    assert result["l0"] == 1.0
    assert 0 < result["l6"] < 1
    assert result["seconds"] == 2.0
    assert '"stage": "score"' in run.with_suffix(".trace.jsonl").read_text()


def test_worked_answers_apply_only_to_the_very_same_request() -> None:
    samples = read_csv(DATASET / "sample_marketing_requests.csv")
    changed = {**samples["case_02"], "as_of": "2000-01-01"}
    asked = {"case_01": samples["case_01"], "case_02": changed}
    assert set(evaluate.worked_answers(asked)) == {"case_01"}


def test_citing_the_request_itself_is_not_an_unread_citation() -> None:
    request = read_csv(DATASET / "sample_marketing_requests.csv")["case_01"]
    records = case_file(request, Evidence())
    events = [{"kind": "context", "text": "case_01"}]
    path = evaluate.trajectory(events, records, ([], {"case_01"}))
    assert path["parts"]["citations"] == 1.0
