"""Questions, briefs and notes are never parsed with patterns in agent or core code."""

import subprocess
import sys
from pathlib import Path

import pytest

CODE = Path(__file__).resolve().parents[1]


def lint(name: str, source: str) -> str:
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "ruff", "check", "--stdin-filename", name, "-"],
        input=source,
        capture_output=True,
        text=True,
        cwd=CODE,
        check=False,
    )
    return done.stdout


@pytest.mark.parametrize("source", ["import re\n", "from re import sub\n", "import regex\n"])
@pytest.mark.parametrize("folder", ["agent", "core"])
def test_ruff_bans_pattern_matching_modules_in_agent_and_core(folder: str, source: str) -> None:
    assert "TID251" in lint(f"{folder}/x.py", source)


def test_evaluation_code_may_still_use_them() -> None:
    assert "TID251" not in lint("evaluation/x.py", "import re\n")
