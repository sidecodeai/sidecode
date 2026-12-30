"""A83: a self-hosted gateway suggests replies with the polish provider and a model of its own."""

from __future__ import annotations

from pathlib import Path

import pytest

from rc_gateway.app import build_state
from rc_gateway.config import PolishConfig
from rc_gateway.suggestions import mount_suggestions
from rc_gateway.suggestions.config import SuggestionConfig, load_suggestion_config

from ..conftest import make_config

POLISH = PolishConfig("https://llm.invalid/v1", "k", models=(), timeout_seconds=1)
NO_POLISH = PolishConfig("", "", models=(), timeout_seconds=1)


def test_the_model_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert load_suggestion_config({}) == SuggestionConfig()
    assert load_suggestion_config({"SUGGEST_MODEL": "  small  "}) == SuggestionConfig("small")
    monkeypatch.setenv("SUGGEST_MODEL", "from-the-environment")
    assert load_suggestion_config().model == "from-the-environment"


@pytest.mark.parametrize(
    ("polish", "model", "offered"),
    [(POLISH, "small", True), (POLISH, "", False), (NO_POLISH, "small", False)],
)
def test_it_takes_the_polish_provider_and_the_model(
    tmp_path: Path, polish: PolishConfig, model: str, offered: bool
) -> None:
    state = build_state(make_config(tmp_path, polish=polish))
    assert state.suggestions_view() == {"enabled": False}
    service = mount_suggestions(state, config=SuggestionConfig(model))
    assert (service is not None) is offered
    assert state.suggestions is service and state.hub.suggestions is service
    assert state.suggestions_view() == {"enabled": offered}
