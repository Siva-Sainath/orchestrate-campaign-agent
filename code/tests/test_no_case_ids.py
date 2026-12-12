"""No branch or constant in the agent or the rules may be keyed on a case id."""

import re
from pathlib import Path

import pytest

CODE = Path(__file__).resolve().parents[1]
FILES = sorted([*(CODE / "agent").glob("*.py"), *(CODE / "core").glob("*.py")])


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_literal_case_id(path: Path) -> None:
    assert not re.search(r"case_\d+", path.read_text())
