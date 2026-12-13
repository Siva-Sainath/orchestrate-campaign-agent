"""The HTTP service: health, readiness, metrics, token, rate limit, body cap and the row gate.
No model call: the plan function is replaced by a stub."""

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from data import DATASET

from budget import BudgetExceededError, Meter
from service.app import MAX_BODY_BYTES, RefusedError, Reply, Request, Service, serve
from service.ratelimit import Limiter

TOKEN = "t" * 40
ROW = {"case_id": "case_52", "rationale": "Fund the eligible placement."}


def stub(case_id: str) -> dict[str, str]:
    if case_id == "case_unknown":
        raise KeyError(case_id)
    if case_id == "case_broke":
        raise RefusedError(case_id)
    if case_id == "case_over":
        raise BudgetExceededError("service $5/5")
    if case_id == "case_crash":
        raise RuntimeError("secret detail that must not leak")
    return ROW


def make(tmp_path: Path, **more: Any) -> Service:
    meter = Meter("service", "service", tmp_path / "spend.jsonl")
    return Service(TOKEN, meter, DATASET, tmp_path, stub, **more)


def call(service: Service, method: str, path: str, **more: Any) -> Reply:
    body = more.get("body", b"")
    return service.handle(
        Request(
            method=method,
            path=path,
            caller=more.get("caller", "10.0.0.1"),
            auth=more.get("auth", f"Bearer {TOKEN}"),
            size=more.get("size", len(body)),
            read=lambda n: body[:n],
        )
    )


def plan(service: Service, case_id: object, **more: Any) -> Reply:
    return call(service, "POST", "/plan", body=json.dumps({"case_id": case_id}).encode(), **more)


def test_a_short_token_is_refused_at_start(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="at least 32"):
        Service("short", Meter("service", "service"), DATASET, tmp_path, stub)


def test_health_needs_no_token_and_readiness_names_each_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make(tmp_path)
    assert call(service, "GET", "/healthz", auth=None) == Reply(200, {"status": "ok"})
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    ready = call(service, "GET", "/readyz", auth=None)
    assert ready.status == 200
    assert isinstance(ready.body, dict)
    assert set(ready.body) == {"dataset_readable", "api_key_set", "spend_left", "traces_writable"}
    monkeypatch.delenv("OPENAI_API_KEY")
    missing = call(service, "GET", "/readyz", auth=None)
    assert missing.status == 503
    assert missing.body == {**ready.body, "api_key_set": False}


def test_metrics_and_plans_need_the_token(tmp_path: Path) -> None:
    service = make(tmp_path, limiter=Limiter(per_minute=60, burst=10))
    assert call(service, "GET", "/metrics", auth=None).status == 401
    assert plan(service, "case_52", auth="Bearer wrong").status == 401
    assert plan(service, "case_52").body == {"row": ROW}
    text = call(service, "GET", "/metrics").body
    assert isinstance(text, str)
    assert 'plans_total{outcome="ok"} 1' in text
    assert 'http_responses_total{outcome="401"} 2' in text
    assert "agent_spend_cap_usd 5.0000" in text


def test_each_caller_is_rate_limited_on_its_own(tmp_path: Path) -> None:
    now = [0.0]
    service = make(tmp_path, limiter=Limiter(per_minute=6, burst=2, clock=lambda: now[0]))
    assert [plan(service, "case_52").status for _ in range(3)] == [200, 200, 429]
    refused = plan(service, "case_52")
    assert refused.headers == (("Retry-After", "11"),)
    assert plan(service, "case_52", caller="10.0.0.2").status == 200
    now[0] = 10.0
    assert plan(service, "case_52").status == 200


def test_a_wrong_token_also_spends_the_rate_limit(tmp_path: Path) -> None:
    service = make(tmp_path, limiter=Limiter(per_minute=1, burst=2))
    assert [plan(service, "x", auth="Bearer guess").status for _ in range(3)] == [401, 401, 429]


@pytest.mark.parametrize(
    ("case_id", "status"),
    [
        ("case_unknown", 404),
        ("case_broke", 422),
        ("case_over", 503),
        ("case_crash", 500),
        (52, 400),
    ],
)
def test_every_failure_has_its_own_status_and_never_leaks_detail(
    tmp_path: Path, case_id: object, status: int
) -> None:
    reply = plan(make(tmp_path), case_id)
    assert reply.status == status
    assert "secret" not in json.dumps(reply.body)
    assert "row" not in reply.body


def test_a_large_or_broken_body_is_refused_unread(tmp_path: Path) -> None:
    service = make(tmp_path)
    big = call(service, "POST", "/plan", body=b"{}", size=MAX_BODY_BYTES + 1)
    assert big.status == 413
    assert call(service, "POST", "/plan", body=b"not json").status == 400
    assert call(service, "GET", "/plan").status == 404


def test_when_every_worker_is_busy_a_plan_waits_outside(tmp_path: Path) -> None:
    service = make(tmp_path, busy=threading.BoundedSemaphore(1))
    service.busy.acquire()
    assert plan(service, "case_52").status == 503
    service.busy.release()
    assert plan(service, "case_52").status == 200


@pytest.fixture
def live(tmp_path: Path) -> Iterator[str]:
    server = serve(make(tmp_path), ("127.0.0.1", 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_the_real_server_answers_over_http(live: str) -> None:
    with urllib.request.urlopen(f"{live}/healthz", timeout=5) as response:  # noqa: S310
        assert json.load(response) == {"status": "ok"}
    sent = urllib.request.Request(  # noqa: S310  # local test server
        f"{live}/plan",
        data=b'{"case_id": "case_52"}',
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    with urllib.request.urlopen(sent, timeout=5) as response:  # noqa: S310
        assert json.load(response) == {"row": ROW}
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(f"{live}/metrics", timeout=5)  # noqa: S310
    assert refused.value.code == 401
    refused.value.close()


def test_an_empty_setting_keeps_the_safe_default(monkeypatch: pytest.MonkeyPatch) -> None:
    import serve  # noqa: PLC0415  # serve.py edits sys.path on import; keep it local to this test

    monkeypatch.setenv("SERVICE_HOST", "")
    assert serve.setting("SERVICE_HOST", "127.0.0.1") == "127.0.0.1"
    monkeypatch.setenv("SERVICE_HOST", "0.0.0.0")  # noqa: S104  # the value under test
    assert serve.setting("SERVICE_HOST", "127.0.0.1") == "0.0.0.0"  # noqa: S104


def test_the_image_runs_as_a_user_with_a_health_check_and_no_secret() -> None:
    here = Path(__file__).resolve().parents[1]
    docker = (here / "Dockerfile").read_text()
    ignored = (here / ".dockerignore").read_text().splitlines()
    assert "USER agent" in docker
    assert "HEALTHCHECK" in docker
    assert "/healthz" in docker
    assert ".env" not in docker.replace(".env.", "")
    assert {".env", ".env.*", "spend.jsonl", "traces", "tests"} <= set(ignored)


def test_the_server_starts_without_a_key_and_reports_it_in_readiness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Found by the container smoke test: the model client was built at start and crashed."""
    import serve  # noqa: PLC0415  # serve.py edits sys.path on import; keep it local to this test

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    plan_one = serve.planner(Meter("service", "service", tmp_path / "spend.jsonl"))
    service = Service(
        TOKEN, Meter("service", "service", tmp_path / "s.jsonl"), DATASET, tmp_path, plan_one
    )
    assert call(service, "GET", "/healthz", auth=None).status == 200
    ready = call(service, "GET", "/readyz", auth=None)
    assert ready.status == 503
    assert isinstance(ready.body, dict)
    assert ready.body["api_key_set"] is False
