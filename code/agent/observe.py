"""Send each model call and failure to Langfuse, only if keys are configured."""

from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from typing import Any

from langfuse import Langfuse


@lru_cache(maxsize=1)
def client() -> Langfuse | None:
    return Langfuse() if os.environ.get("LANGFUSE_PUBLIC_KEY") else None


def trace_id(subject: str) -> str:
    """The same "run:case" always means the same trace."""
    return str(Langfuse.create_trace_id(seed=subject))


@lru_cache(maxsize=1)
def commit() -> str:
    """The code version a trace came from; unknown outside a git checkout."""
    done = subprocess.run(  # fixed arguments
        ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout.strip() or "unknown"


def send(row: dict[str, Any], sent: Any = None, received: Any = None) -> None:
    langfuse = client()
    if langfuse is None:
        return
    failed = "error" in row or "why" in row
    kept = ("case", "run", "effort", "seconds")
    fields: dict[str, Any] = {
        "trace_context": {"trace_id": trace_id(f"{row['run']}:{row['case']}")},
        "name": f"{row['case']}:{row['stage']}",
        "input": sent,
        "output": received,
        "metadata": {**{k: row[k] for k in kept if k in row}, "commit": commit()},
        "level": "ERROR" if failed else "DEFAULT",
        "status_message": row.get("error") or str(row.get("why", "")) or None,
    }
    if failed:
        langfuse.start_observation(as_type="guardrail", **fields).end()
        return
    if "model" not in row:
        langfuse.start_observation(as_type="span", **fields).end()
        return
    langfuse.start_observation(
        as_type="generation",
        model=row["model"],
        usage_details={"input": row["in"], "output": row["out"], "cached": row["cached"]},
        cost_details={"total": row["usd"]},
        **fields,
    ).end()


def score(subject: str, name: str, value: float) -> bool:
    """One evaluator score for a "run:case" subject, which always maps to the same trace id."""
    langfuse = client()
    if langfuse is None:
        return False
    found = trace_id(subject)
    langfuse.create_score(
        name=name,
        value=float(value),
        trace_id=found,
        score_id=f"{found}-{name}",
        data_type="NUMERIC",
        comment=subject,
    )
    return True


def flush() -> None:
    langfuse = client()
    if langfuse is not None:
        langfuse.flush()
