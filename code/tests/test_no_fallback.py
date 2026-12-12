"""Code never writes a plan: no rules-only planner, no "Not decided" row, no agent-off path."""

import ast
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1] / "agent"
RULE_BREAKERS = ("baseline", "allocate", "directives", "decide", "designs")


def test_nothing_in_the_agent_imports_a_rules_only_planner() -> None:
    for path in AGENT.glob("*.py"):
        tree = ast.parse(path.read_text())
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        assert not set(names) & set(RULE_BREAKERS), path


def test_the_rules_only_planner_files_are_gone() -> None:
    assert not [p for p in RULE_BREAKERS if (AGENT / f"{p}.py").exists()]


def test_no_code_path_writes_a_not_decided_row() -> None:
    for path in AGENT.glob("*.py"):
        assert "def not_decided" not in path.read_text(), path
