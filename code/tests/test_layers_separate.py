"""Three layers stay apart: the runtime agent never imports the offline evaluator.

Agent evaluator: agent/rulecheck.py, checks.py, recommender.py. Offline evaluator: evaluation/.
Test suite: tests/. Runtime code (agent, core, main, budget) imports nothing from evaluation/.
"""

import ast
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
EVAL_MODULES = {p.stem for p in (CODE / "evaluation").glob("*.py")} | {"evaluation", "layers"}
EVAL_MODULES -= {"__init__"}
RUNTIME = [
    *(CODE / "agent").glob("*.py"),
    *(CODE / "core").glob("*.py"),
    CODE / "main.py",
    CODE / "budget.py",
]


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def test_runtime_never_imports_evaluation() -> None:
    runtime_names = {p.stem for p in RUNTIME}
    bad = {
        p.name: sorted((_imports(p) & EVAL_MODULES) - runtime_names)
        for p in RUNTIME
        if (_imports(p) & EVAL_MODULES) - runtime_names
    }
    assert not bad, bad


def test_evaluation_does_not_write_agent_memory() -> None:
    """The offline evaluator reads results; it never writes into the agent's memory folder."""
    for path in (CODE / "evaluation").rglob("*.py"):
        text = path.read_text()
        assert "memory/" not in text or "write" not in text.split("memory/")[0][-60:], path.name
