"""Every model name is a setting: an environment variable per role, with a default."""

from __future__ import annotations

import os

DEFAULTS = {
    "reader": "gpt-6-luna",
    "analyst": "gpt-6-luna",
    "vision": "gpt-6-luna",
    "planner": "gpt-6.1-terra",
    "critic": "gpt-6-luna",
    "freehand": "gpt-6.2-sol",
    "extractor": "gpt-6-luna",
    "judge": "gpt-6.1-terra",
    "agent": "gpt-6.1-terra",
    "recommender": "gpt-6-luna",
}


def model(role: str) -> str:
    """READER_MODEL, ANALYST_MODEL, VISION_MODEL, PLANNER_MODEL and so on."""
    # An empty value (a copied .env.example) counts as unset.
    return os.environ.get(f"{role.upper()}_MODEL") or DEFAULTS[role]


def rounds() -> int:
    """AGENT_MAX_ROUNDS: rounds per case (default 2; 1 turns the feedback loop off)."""
    return max(1, int(os.environ.get("AGENT_MAX_ROUNDS") or "2"))
