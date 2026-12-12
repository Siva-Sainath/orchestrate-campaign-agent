"""Rows already finished, saved as they arrive so a crash loses nothing."""

from __future__ import annotations

import json
import threading
from pathlib import Path


class Checkpoint:
    def __init__(self, out: Path) -> None:
        self.path = out.with_suffix(".rows.jsonl")
        self.lock = threading.Lock()

    def load(self) -> dict[str, dict[str, str]]:
        if not self.path.exists():
            return {}
        saved = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                saved.append(json.loads(line))
            except json.JSONDecodeError:  # a line cut short by the crash is redone
                continue
        return {row["case_id"]: row for row in saved}

    def add(self, row: dict[str, str]) -> None:
        with self.lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
