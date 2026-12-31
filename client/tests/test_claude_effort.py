"""A new effort level for a Claude that runs (`agents/claude/effort.py`).

The CLI takes one while it runs, so a restart is left for one that does not. What a restart does to
the messages is in `test_claude_restart.py`.
"""

from __future__ import annotations

from typing import Any

import pytest

from rc_client.agents.claude import adapter, effort
from tests.claude_helpers import (
    RESTARTING,
    Answers,
    Bench,
    Cli,
    Request,
    knows_no_such_request,
    newest,
    too_slow,
)
from tests.claude_helpers import bench as bench


def takes_it_and_does_not_know_it(cli: Cli, request: Request) -> Request:
    if request["subtype"] == "apply_flag_settings":
        return {}
    return {"effective": {}, "sources": []}


def stays_at_its_level(cli: Cli, request: Request) -> Request:
    """The person's environment sets one, which outranks what anybody asks."""
    if request["subtype"] == "apply_flag_settings":
        return {}
    return {"applied": {"effort": "high"}, "effective": {"effortLevel": "low"}, "sources": []}


def has_no_levels(cli: Cli, request: Request) -> Request:
    """A model without them: the setting is kept for the next model."""
    if request["subtype"] == "apply_flag_settings":
        return {}
    return {"applied": {"effort": None}, "effective": {"effortLevel": "low"}, "sources": []}


def answers_late(cli: Cli, request: Request) -> Request:
    """On a busy computer: it does as it is asked, and nobody waits for the answer that long."""
    newest(cli, request)
    raise too_slow(request["subtype"])


@pytest.mark.parametrize("level", ["low", "xhigh", "max"])
async def test_a_running_claude_takes_a_new_level(bench: Bench, level: str) -> None:
    await bench.set_effort(level)
    [cli] = bench.claudes.started
    assert cli.level == level

    await bench.runner.send("go", block_id="r1")

    assert bench.claudes.prompts == [["go"]]
    assert bench.conversation == [("user_message", "go"), ("turn_started", "")]


async def test_a_model_without_levels_is_no_reason_for_a_restart(bench: Bench) -> None:
    bench.claudes.answers = has_no_levels
    await bench.set_effort("low")
    await bench.runner.send("go", block_id="r1")
    assert bench.claudes.prompts == [["go"]]


@pytest.mark.parametrize(
    "answers", [knows_no_such_request, takes_it_and_does_not_know_it, stays_at_its_level]
)
async def test_one_that_does_not_take_it_is_restarted_for_the_next_message(
    bench: Bench, answers: Answers
) -> None:
    bench.claudes.answers = answers
    await bench.set_effort("low")
    assert len(bench.claudes.started) == 1, "nothing is stopped before there is a message"

    await bench.runner.send("go", block_id="r1")
    await bench.runner.send("on", block_id="r2")

    assert [(cli.level, cli.prompts) for cli in bench.claudes.started] == [
        ("high", []),
        ("low", ["go", "on"]),
    ]
    assert bench.said("user_message", "notice")[:2] == [
        ("user_message", "go"),
        ("notice", RESTARTING),
    ]


async def test_a_level_it_missed_is_offered_again_before_a_restart(bench: Bench) -> None:
    bench.claudes.answers = knows_no_such_request
    await bench.set_effort("low")
    bench.claudes.answers = newest

    await bench.runner.send("go", block_id="r1")

    assert [(cli.level, cli.prompts) for cli in bench.claudes.started] == [("low", ["go"])]


async def test_one_that_answers_late_is_not_restarted(bench: Bench) -> None:
    """It reads the request before the message, and starting another would take it longer still."""
    bench.claudes.answers = answers_late
    await bench.set_effort("low")

    await bench.runner.send("go", block_id="r1")

    [cli] = bench.claudes.started
    assert (cli.level, cli.prompts) == ("low", ["go"])
    assert bench.conversation == [("user_message", "go"), ("turn_started", "")]


async def test_what_was_not_confirmed_is_asked_for_again(bench: Bench) -> None:
    asked = []

    def counted(cli: Cli, request: Request) -> Request:
        asked.append(request["subtype"])
        return newest(cli, request)

    bench.claudes.answers = answers_late
    await bench.set_effort("low")
    bench.claudes.answers = counted
    await bench.runner.send("go", block_id="r1")
    await bench.runner.send("on", block_id="r2")
    assert asked == ["apply_flag_settings", "get_settings"], "once it is confirmed, that is that"


async def test_a_level_taken_back_before_it_was_confirmed_is_taken_back(bench: Bench) -> None:
    bench.claudes.answers = answers_late
    await bench.set_effort("low")
    bench.claudes.answers = newest
    await bench.set_effort("high")
    await bench.runner.send("go", block_id="r1")
    assert [(cli.level, cli.prompts) for cli in bench.claudes.started] == [("high", ["go"])]


async def test_a_level_chosen_while_claude_starts_is_not_lost(bench: Bench) -> None:
    async def meanwhile() -> None:
        bench.claudes.while_starting = None
        await bench.set_effort("low")

    bench.claudes.while_starting = meanwhile
    await bench.restart()
    assert bench.claudes.started[-1].level == "high"

    await bench.runner.send("go", block_id="r1")

    assert [cli.level for cli in bench.claudes.started] == ["high", "low"]


async def test_a_level_chosen_right_before_claude_starts_is_the_one_it_has(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The folder with the person's skills is made first; the level taken back then is offered."""

    async def meanwhile(sources: Any) -> None:
        await bench.set_effort("low")

    monkeypatch.setattr(adapter.personal, "plugin_for", meanwhile)
    await bench.restart()
    [_, cli] = bench.claudes.started
    assert cli.level == "low"

    await bench.set_effort("high")
    assert cli.level == "high"


async def test_a_client_without_the_private_request_takes_none() -> None:
    assert not await effort.change(object(), "low")
    assert not await effort.change(None, "low")
