"""A run must survive a failing case: finished rows are kept and nothing partial is submitted."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import run
from data import DATASET, ROOT, read_csv
from form import ConstraintForm
from plan import to_row

REQUESTS = DATASET / "sample_marketing_requests.csv"


def design(job: Any) -> dict[str, Any]:
    return {
        "allocations": [],
        "unallocated_budget_usd": float(job.task.request["budget_usd"]),
        "decision_metrics": [],
        "comparisons": [],
        "creative_recommendations": [],
        "evidence": [],
        "rationale": "nothing",
    }


def go(monkeypatch: pytest.MonkeyPatch, out: Path, broken: str, *extra: str) -> int:
    def fill(session: Any, _records: Any) -> ConstraintForm:
        if session.case_id == broken:
            raise ConnectionError("model unreachable")
        return ConstraintForm(limits=[])

    monkeypatch.setenv("OPENAI_API_KEY", "not-a-key")
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.setattr(run, "load_dotenv", lambda *_: None)
    monkeypatch.setattr(run, "fill", fill)
    monkeypatch.setattr(
        run,
        "solve_case",
        lambda task, _s, _f: to_row(task.request["case_id"], design(SimpleNamespace(task=task))),
    )
    argv = ["main.py", "--bucket", "bakeoff", "--requests", str(REQUESTS), "--out", str(out)]
    argv += ["--case", "case_01", "--case", "case_02", *extra]
    monkeypatch.setattr("sys.argv", argv)
    return run.main()


def test_a_failed_case_keeps_the_others_and_resume_finishes_only_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    out = tmp_path / "output.csv"
    assert go(monkeypatch, out, "case_02") == 1
    assert not out.exists()
    assert go(monkeypatch, out, "case_01", "--resume") == 0
    assert list(read_csv(out)) == ["case_01", "case_02"]
    assert not out.with_suffix(".rows.jsonl").exists()


def test_saved_rows_are_kept_by_default_and_dropped_only_with_fresh(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    out = tmp_path / "output.csv"
    go(monkeypatch, out, "case_02")
    assert out.with_suffix(".rows.jsonl").exists()
    assert go(monkeypatch, out, "none") == 0  # resumed without a flag
    go(monkeypatch, out, "case_02")
    assert go(monkeypatch, out, "none", "--fresh") == 0


def test_no_flags_means_the_full_scored_run_at_the_repo_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.argv", ["main.py"])
    args = run.parse_args()
    assert args.out == ROOT / "output.csv"
    assert args.requests == DATASET / "marketing_requests.csv"
    assert (args.bucket, args.workers, args.case, args.fresh) == ("run2", 4, None, False)


def test_the_kickoff_template_is_still_just_the_header() -> None:
    lines = (DATASET / "output.csv").read_text().splitlines()
    assert lines == [",".join(__import__("plan").COLUMNS)]


def test_the_writer_refuses_to_write_a_row_with_a_key_the_samples_do_not_use(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    out = tmp_path / "output.csv"
    good = to_row(
        "case_01", design(SimpleNamespace(task=SimpleNamespace(request={"budget_usd": "1"})))
    )
    assert good["comparisons_json"] == "[]"

    def bad_row(task: Any, _s: Any, _f: Any) -> dict[str, str]:
        row = to_row(task.request["case_id"], design(SimpleNamespace(task=task)))
        return {**row, "comparisons_json": '[{"verdict":"pass"}]'}

    go(monkeypatch, out, "none")
    out.unlink()
    out.with_suffix(".rows.jsonl").unlink(missing_ok=True)
    monkeypatch.setattr(run, "solve_case", bad_row)
    monkeypatch.setattr(
        "sys.argv",
        [
            "main.py",
            "--requests",
            str(REQUESTS),
            "--out",
            str(out),
            "--bucket",
            "bakeoff",
            "--case",
            "case_01",
            "--fresh",
        ],
    )
    assert run.main() == 1
    assert not out.exists()
