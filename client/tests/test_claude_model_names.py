"""Which model each of Claude Code's names runs, read from the CLI's own list."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude import initialize, model_names, plugin
from rc_client.agents.claude.model_names import named, read_names
from rc_client.helper_process import Finished
from rc_client.models import Choice

SOURCES = ("project", "local")
OLDER: list[dict[str, Any]] = [
    {"value": "default", "displayName": "Default (recommended)", "description": "Opus 5.6 · For"},
    {"value": "opus", "displayName": "Opus", "description": "Opus 5.6 · For complex work"},
    {"value": "sonnet", "displayName": "Sonnet", "description": "Sonnet 5.6 · Most efficient"},
]
NEWER: list[dict[str, Any]] = [
    {"value": "default", "displayName": "Default (recommended)", "description": "Opus 5.6 · For"},
    {"value": "opus", "displayName": "Opus 5.6", "description": "For complex work"},
    {"value": "sonnet", "displayName": "Sonnet 5.6", "description": "Most efficient"},
    {"value": "claude-opus-5-5", "displayName": "Opus 5.5", "overflow": True},
]


def answered(models: Any) -> Finished:
    frames = [
        {"type": "system", "subtype": "status"},
        {
            "type": "control_response",
            "response": {"subtype": "success", "response": {"models": models}},
        },
    ]
    return Finished(0, "\n".join(map(json.dumps, frames)).encode() + b"\n")


class Claude:
    """The stand-in for the CLI: how often it was asked, and what it answers next."""

    def __init__(self, answer: Finished | Exception) -> None:
        self.answer = answer
        self.asked: list[tuple[tuple[str, ...], dict[str, Any]]] = []

    async def __call__(self, *argv: str, **how: Any) -> Finished:
        self.asked.append((argv, how))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Clock:
    now = 1000.0

    def monotonic(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(model_names, "time", clock)
    monkeypatch.setattr(model_names, "_kept", {})
    return clock


def claude(monkeypatch: pytest.MonkeyPatch, answer: Finished | Exception) -> Claude:
    stand_in = Claude(answer)
    monkeypatch.setattr(initialize, "run_helper", stand_in)
    return stand_in


def labels(models: list[Choice]) -> dict[str, str]:
    return {model.id: model.label for model in models}


@pytest.mark.parametrize("listed", [OLDER, NEWER], ids=["in the description", "in the name"])
def test_an_alias_is_named_by_the_version_it_runs(listed: list[dict[str, Any]]) -> None:
    assert read_names(listed, plugin.MODELS) == {
        "default": "Default (Opus 5.6)",
        "opus": "Opus 5.6",
        "sonnet": "Sonnet 5.6",
    }


def test_a_row_that_says_no_version_of_its_own_model_names_nothing() -> None:
    listed: list[dict[str, Any]] = [
        {"value": "default", "displayName": "Default", "description": "Opus with 1M context"},
        {"value": "opus", "displayName": "my-relay-opus", "description": "Custom Opus model"},
        {"value": "sonnet", "displayName": "Sonnet", "description": "Faster than Opus 5.6"},
        {"value": "haiku", "displayName": None, "description": 7},
        {"displayName": "Fable 5.2"},
    ]

    assert read_names(listed, plugin.MODELS) == {}


async def test_the_offered_models_keep_their_ids_and_order(
    monkeypatch: pytest.MonkeyPatch, clock: Clock, tmp_path: Path
) -> None:
    asked = claude(monkeypatch, answered(NEWER)).asked

    models = await named(str(tmp_path / "claude"), plugin.MODELS, SOURCES)

    assert [model.id for model in models] == [model.id for model in plugin.MODELS]
    assert labels(models) == {
        "default": "Default (Opus 5.6)",
        "fable": "Fable",
        "opus": "Opus 5.6",
        "sonnet": "Sonnet 5.6",
        "haiku": "Haiku",
    }
    [(argv, how)] = asked
    assert json.loads(argv[argv.index("--settings") + 1]) == {"disableAllHooks": True}
    assert {"--strict-mcp-config", "--no-session-persistence"} <= set(argv)
    assert argv[argv.index("--setting-sources") + 1] == "project,local"
    assert json.loads(how["given"])["request"] == {"subtype": "initialize"}


async def test_the_cli_is_asked_again_after_an_hour_and_after_an_update(
    monkeypatch: pytest.MonkeyPatch, clock: Clock, tmp_path: Path
) -> None:
    stand_in = claude(monkeypatch, answered(OLDER))
    binary = tmp_path / "claude"
    binary.symlink_to(tmp_path / "2.1.358")

    await named(str(binary), plugin.MODELS, SOURCES)
    clock.now += model_names.KEPT_S - 1
    await named(str(binary), plugin.MODELS, SOURCES)
    assert len(stand_in.asked) == 1

    clock.now += 2
    await named(str(binary), plugin.MODELS, SOURCES)
    assert len(stand_in.asked) == 2

    binary.unlink()
    binary.symlink_to(tmp_path / "2.1.359")
    await named(str(binary), plugin.MODELS, SOURCES)
    assert len(stand_in.asked) == 3


@pytest.mark.parametrize(
    "failure",
    [TimeoutError(), FileNotFoundError(), Finished(1, b""), answered(None)],
    ids=["too slow", "gone", "silent", "no list"],
)
async def test_a_cli_that_does_not_say_leaves_the_names_as_they_were(
    failure: Finished | Exception, monkeypatch: pytest.MonkeyPatch, clock: Clock, tmp_path: Path
) -> None:
    stand_in = claude(monkeypatch, failure)
    binary = str(tmp_path / "claude")

    assert await named(binary, plugin.MODELS, SOURCES) == plugin.MODELS
    await named(binary, plugin.MODELS, SOURCES)
    assert len(stand_in.asked) == 1

    clock.now += model_names.FAILED_KEPT_S + 1
    stand_in.answer = answered(NEWER)
    assert labels(await named(binary, plugin.MODELS, SOURCES))["opus"] == "Opus 5.6"

    clock.now += model_names.KEPT_S + 1
    stand_in.answer = failure
    assert labels(await named(binary, plugin.MODELS, SOURCES))["opus"] == "Opus 5.6"
