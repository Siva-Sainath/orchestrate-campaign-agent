"""HTTP routes. Standard library only; one thread per connection, a fixed number of plans at once.

GET  /healthz   liveness, no token
GET  /readyz    readiness checks by name, no token, no values
GET  /metrics   counters, timings and spend (token)
POST /plan      {"case_id": "..."} -> one checked row (token, rate limit, spend cap)
"""

from __future__ import annotations

import hmac
import json
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from budget import BudgetExceededError, Meter
from service.health import readiness, spend_gauges
from service.metrics import Metrics
from service.ratelimit import Limiter

MAX_BODY_BYTES = 1024  # a plan request is one case ID; anything larger is refused unread
SHORTEST_TOKEN = 32  # characters; a shorter shared secret is refused at start
# Seconds a connection may sit idle before the server closes it, so a client that connects and
# sends nothing (slowloris) cannot hold a thread for ever. Picked by hand; a plan request is tiny.
REQUEST_TIMEOUT_S = 30.0


class RefusedError(Exception):
    """The finished row broke a rule; it is reported, never returned."""


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    caller: str
    auth: str | None
    size: int
    read: Callable[[int], bytes]


@dataclass(frozen=True)
class Reply:
    status: int
    body: dict[str, Any] | str
    headers: tuple[tuple[str, str], ...] = ()


@dataclass
class Service:
    token: str
    meter: Meter
    dataset: Path
    traces: Path
    plan: Callable[[str], dict[str, str]]
    limiter: Limiter = field(default_factory=lambda: Limiter(per_minute=6, burst=3))
    metrics: Metrics = field(default_factory=Metrics)
    busy: threading.BoundedSemaphore = field(default_factory=lambda: threading.BoundedSemaphore(2))

    def __post_init__(self) -> None:
        if len(self.token) < SHORTEST_TOKEN:
            msg = f"SERVICE_TOKEN must be at least {SHORTEST_TOKEN} characters"
            raise ValueError(msg)

    def handle(self, request: Request) -> Reply:
        route = (request.method, request.path)
        if route == ("GET", "/healthz"):
            reply = Reply(200, {"status": "ok"})
        elif route == ("GET", "/readyz"):
            checks = readiness(self.dataset, self.meter, self.traces)
            reply = Reply(200 if all(checks.values()) else 503, checks)
        elif route == ("GET", "/metrics"):
            reply = self.gate(request) or Reply(200, self.metrics.text(spend_gauges(self.meter)))
        elif route == ("POST", "/plan"):
            reply = self.gate(request) or self.plan_reply(request)
        else:
            reply = Reply(404, {"error": "no such route"})
        self.metrics.count("http_responses_total", str(reply.status))
        return reply

    def gate(self, request: Request) -> Reply | None:
        """Rate limit by client address first, so a wrong token cannot be guessed fast."""
        allowed, wait = self.limiter.allow(request.caller)
        if not allowed:
            return Reply(429, {"error": "rate limited"}, (("Retry-After", str(int(wait) + 1)),))
        given = (request.auth or "").removeprefix("Bearer ")
        if not hmac.compare_digest(given.encode(), self.token.encode()):
            return Reply(401, {"error": "missing or wrong token"})
        return None

    def plan_reply(self, request: Request) -> Reply:
        if request.size < 0:
            return Reply(400, {"error": "Content-Length must be a whole number, zero or more"})
        if request.size > MAX_BODY_BYTES:
            return Reply(413, {"error": f"body over {MAX_BODY_BYTES} bytes"})
        try:
            case_id = json.loads(request.read(request.size))["case_id"]
        except (ValueError, KeyError, TypeError, RecursionError, OSError):
            return Reply(400, {"error": 'send {"case_id": "..."}'})
        if not isinstance(case_id, str):
            return Reply(400, {"error": "case_id must be a string"})
        if not self.busy.acquire(blocking=False):
            return Reply(503, {"error": "all workers busy"}, (("Retry-After", "30"),))
        try:
            return self.run(case_id)
        finally:
            self.busy.release()

    def run(self, case_id: str) -> Reply:
        started = time.monotonic()
        try:
            row = self.plan(case_id)
        except KeyError:
            return Reply(404, {"error": "unknown case_id"})
        except BudgetExceededError:
            self.metrics.count("plans_total", "over_budget")
            return Reply(503, {"error": "spend cap reached"})
        except RefusedError:
            self.metrics.count("plans_total", "refused")
            return Reply(422, {"error": "the plan broke a rule and was not returned"})
        except Exception as error:  # noqa: BLE001  # one failure must not stop the server
            self.metrics.count("plans_total", "failed")
            log({"case": case_id, "error": type(error).__name__})
            return Reply(500, {"error": "plan failed"})
        self.metrics.count("plans_total", "ok")
        self.metrics.time("plan", time.monotonic() - started)
        return Reply(200, {"row": row})


def log(event: dict[str, Any]) -> None:
    """One JSON line per event on stderr. Route and status only: never a body or a header."""
    sys.stderr.write(json.dumps({"at": round(time.time(), 3), **event}) + "\n")


def content_length(value: str | None) -> int:
    """The declared body size; -1 when the header is not a whole number of zero or more."""
    if value is None or not value.strip():
        return 0
    try:
        size = int(value)
    except ValueError:
        return -1
    return size if size >= 0 else -1


def handler(service: Service) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "campaign-agent"
        timeout = REQUEST_TIMEOUT_S
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:  # base signature
            """Replaced by `log`, which writes JSON."""

        def answer(self) -> None:
            reply = service.handle(
                Request(
                    method=self.command,
                    path=self.path,
                    caller=self.client_address[0],
                    auth=self.headers.get("Authorization"),
                    size=content_length(self.headers.get("Content-Length")),
                    read=self.rfile.read,
                )
            )
            text = isinstance(reply.body, str)
            data = (reply.body if isinstance(reply.body, str) else json.dumps(reply.body)).encode()
            self.send_response(reply.status)
            self.send_header("Content-Type", "text/plain" if text else "application/json")
            self.send_header("Content-Length", str(len(data)))
            for name, value in reply.headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)
            log({"method": self.command, "path": self.path, "status": reply.status})

        do_GET = answer  # noqa: N815  # names fixed by BaseHTTPRequestHandler
        do_POST = answer  # noqa: N815

    return Handler


class Server(ThreadingHTTPServer):
    """Handler threads are daemons, so a stuck connection never blocks shutdown."""

    daemon_threads = True


def serve(service: Service, address: tuple[str, int]) -> Server:
    return Server(address, handler(service))
