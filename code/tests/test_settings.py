"""An empty value, as in a copied .env.example, counts as unset."""

import pytest
import settings


def test_an_empty_model_setting_falls_back_to_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_MODEL", "")
    assert settings.model("agent") == settings.DEFAULTS["agent"]
    monkeypatch.setenv("AGENT_MODEL", "other-model")
    assert settings.model("agent") == "other-model"


def test_an_empty_round_count_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_MAX_ROUNDS", "")
    assert settings.rounds() == 2


def test_the_agent_default_is_the_model_of_the_submitted_run() -> None:
    assert settings.DEFAULTS["agent"] == "gpt-6.1-terra"
