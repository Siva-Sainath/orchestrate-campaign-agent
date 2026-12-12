from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from budget import CAPS, BudgetExceededError, Meter


class FakeClient:
    def __init__(self) -> None:
        self.calls = 0
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **request: Any) -> Any:
        self.calls += 1
        details = SimpleNamespace(cached_tokens=200)
        usage = SimpleNamespace(input_tokens=1000, output_tokens=100, input_tokens_details=details)
        return SimpleNamespace(usage=usage)


def request(max_output_tokens: int) -> dict[str, Any]:
    return {"model": "gpt-6.2-sol", "input": "hi", "max_output_tokens": max_output_tokens}


def meter(tmp_path: Path, experiment: str = "a") -> Meter:
    return Meter("bakeoff", experiment, tmp_path / "spend.jsonl")


def test_records_the_real_cost(tmp_path: Path) -> None:
    subject = meter(tmp_path)
    subject.create(FakeClient(), request(500))
    expected = (800 * 2.0 + 200 * 0.1 + 100 * 10.0) / 1_000_000
    bucket, experiment = subject.spent()
    assert bucket == experiment == pytest.approx(expected)


def test_refuses_before_calling_when_over_the_experiment_cap(tmp_path: Path) -> None:
    client = FakeClient()
    with pytest.raises(BudgetExceededError):
        meter(tmp_path).create(client, request(700_000))
    assert client.calls == 0


def test_experiments_share_the_bucket_cap(tmp_path: Path) -> None:
    for name in "abcde":
        meter(tmp_path, name)._write(3.0, {})
    with pytest.raises(BudgetExceededError):
        meter(tmp_path, "e").create(FakeClient(), request(200_000))


def test_a_failed_call_keeps_its_reservation(tmp_path: Path) -> None:
    def fail(**_: Any) -> None:
        raise TimeoutError

    subject = meter(tmp_path)
    with pytest.raises(TimeoutError):
        subject.create(SimpleNamespace(responses=SimpleNamespace(create=fail)), request(1000))
    assert subject.spent()[0] > 0.009


def test_unpriced_model_is_refused(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        meter(tmp_path).create(FakeClient(), {**request(10), "model": "unknown"})


def test_the_bakeoff_bucket_is_thirty_one_dollars_and_each_experiment_five() -> None:
    assert (CAPS["bakeoff"].bucket, CAPS["bakeoff"].experiment) == (31.0, 5.0)
