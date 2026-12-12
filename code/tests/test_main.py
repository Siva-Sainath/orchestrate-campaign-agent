from pathlib import Path

import pytest
from data import DATASET

import main

SAMPLE_PLANS = DATASET / "sample_output.csv"
SAMPLE_REQUESTS = DATASET / "sample_marketing_requests.csv"


def run(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr("sys.argv", ["main.py", *args])
    return main.main()


def test_sample_plans_pass_the_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    assert run(monkeypatch, "rules", str(SAMPLE_PLANS), str(SAMPLE_REQUESTS)) == 0


def test_missing_plans_fail(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    empty = tmp_path / "plans.csv"
    empty.write_text(SAMPLE_PLANS.read_text().splitlines()[0] + "\n")
    assert run(monkeypatch, "rules", str(empty), str(SAMPLE_REQUESTS)) == 1


def test_holdout_is_only_read_when_asked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    peeks = tmp_path / "peeks.log"
    monkeypatch.setattr(main, "PEEKS", peeks)
    run(monkeypatch, "score", str(SAMPLE_PLANS))
    assert not peeks.exists()
    assert "held-back" not in capsys.readouterr().out
    run(monkeypatch, "score", str(SAMPLE_PLANS), "--holdout", "test run")
    assert peeks.read_text().count("test run") == 1
    assert "held-back 12/12" in capsys.readouterr().out
