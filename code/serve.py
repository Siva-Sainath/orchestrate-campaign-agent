"""Run the agent as an HTTP service. Not used to produce output.csv; `main.py` writes that.

uv run python serve.py

Settings, all from the environment (see .env.example):
SERVICE_TOKEN             shared secret, at least 32 characters; required
SERVICE_HOST, SERVICE_PORT  where to listen; default 127.0.0.1:8080
SERVICE_PLANS_PER_MINUTE  per client address; default 6
SERVICE_BURST             calls a client may make at once; default 3
SERVICE_WORKERS           plans running at once; default 2
SERVICE_TRACES            trace folder; default code/traces
SPEND_LEDGER              spend ledger; default code/spend.jsonl
Spend uses its own bucket, `service`, capped in budget.py.
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "agent"), str(HERE / "core"), str(HERE)]

import openai  # noqa: E402
from data import DATASET, load_cases, parse_plan, read_csv  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from evidence import Evidence  # noqa: E402
from llm import Session, Trace  # noqa: E402
from rowmodel import problems  # noqa: E402
from rules import Case, check  # noqa: E402
from run import run_case  # noqa: E402
from settings import model  # noqa: E402
from task import Task  # noqa: E402

from budget import Meter  # noqa: E402
from service.app import RefusedError, Service, log, serve  # noqa: E402
from service.ratelimit import Limiter  # noqa: E402

TRACES = Path(os.environ.get("SERVICE_TRACES") or HERE / "traces")


def setting(name: str, default: str) -> str:
    """An empty value counts as unset, so a copied .env.example keeps the safe defaults."""
    return os.environ.get(name) or default


@dataclass(frozen=True)
class Loaded:
    cases: dict[str, Case]
    requests: dict[str, dict[str, str]]
    evidence: Evidence
    base: Session


def planner(meter: Meter) -> Callable[[str], dict[str, str]]:
    """One case at a time through the same path as main.py, with the same written-row checks.

    The dataset and the model client load on the first plan, so a missing key or dataset shows
    in /readyz instead of stopping the server at start."""
    lock = threading.Lock()
    held: list[Loaded] = []

    def loaded() -> Loaded:
        with lock:
            if not held:
                requests_file = DATASET / "marketing_requests.csv"
                TRACES.mkdir(exist_ok=True)
                trace = Trace(TRACES / "service.trace.jsonl")
                client = openai.OpenAI(max_retries=2, timeout=240)
                held.append(
                    Loaded(
                        cases=load_cases(requests_file, DATASET),
                        requests=read_csv(requests_file),
                        evidence=Evidence(DATASET),
                        base=Session(client, meter, trace, model("planner"), "medium"),
                    )
                )
            return held[0]

    def plan(case_id: str) -> dict[str, str]:
        state = loaded()
        task = Task(state.cases[case_id], state.requests[case_id], state.evidence, DATASET)
        row = run_case(task, state.base)
        if check(state.cases[case_id], parse_plan(row)) + problems(row):
            raise RefusedError(case_id)
        return row

    return plan


def main() -> int:
    load_dotenv(HERE / ".env")
    meter = Meter("service", "service")
    service = Service(
        token=setting("SERVICE_TOKEN", ""),
        meter=meter,
        dataset=DATASET,
        traces=TRACES,
        plan=planner(meter),
        limiter=Limiter(
            per_minute=float(setting("SERVICE_PLANS_PER_MINUTE", "6")),
            burst=float(setting("SERVICE_BURST", "3")),
        ),
        busy=threading.BoundedSemaphore(int(setting("SERVICE_WORKERS", "2"))),
    )
    host = setting("SERVICE_HOST", "127.0.0.1")
    port = int(setting("SERVICE_PORT", "8080"))
    log({"event": "listening", "host": host, "port": port})
    serve(service, (host, port)).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
