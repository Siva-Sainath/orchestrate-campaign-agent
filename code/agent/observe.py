"""Send each model call and failure to Langfuse, only if keys are configured."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

from langfuse import Langfuse


@lru_cache(maxsize=1)
def client() -> Langfuse | None:
    return Langfuse() if os.environ.get("LANGFUSE_PUBLIC_KEY") else None


def send(row: dict[str, Any], sent: Any = None, received: Any = None) -> None:
    langfuse = client()
    if langfuse is None:
        return
    failed = "error" in row or "why" in row
    fields: dict[str, Any] = {
        "name": f"{row['case']}:{row['stage']}",
        "input": sent,
        "output": received,
        "metadata": {k: row[k] for k in ("case", "effort", "seconds") if k in row},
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


def flush() -> None:
    langfuse = client()
    if langfuse is not None:
        langfuse.flush()
