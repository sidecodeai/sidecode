"""Commands and messages in one queue, through the real hub and the real Claude runner (A85)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude import adapter, plugin
from rc_client.agents.claude.adapter import ClaudeRunner
from tests.claude_helpers import Bench, Claudes, Cli, until
from tests.helpers import drained
from tests.test_claude_during_a_turn import Team, answering, bench, held, send, story, team
from tests.test_shared_commands import attach

__all__ = ["answering", "attach", "bench", "held", "team"]


@pytest.fixture
def offers(bench: Bench) -> None:
    """The bench's Claude names no capabilities; the real one does."""
    [claude] = bench.device.agents
    claude.capabilities = list(plugin.CAPABILITIES)


def waiting(bench: Bench) -> list[str]:
    return [str(item["text"]) for item in bench.entry.queue]


async def through(bench: Bench, words: str) -> None:
    """Claude takes what it was sent, and its turn on it ends."""
    bench.cli.begins()
    bench.cli.takes(words)
    bench.cli.finishes()
    await bench.cli.heard()
    await drained(bench.entry)


@pytest.mark.usefixtures("offers")
async def test_what_waits_goes_out_in_order_and_one_at_a_time(answering: Bench) -> None:
    lines = ["/compact one", "first", "/compact two", "/compact three", "second"]
    for line in lines:
        assert await send(answering, line, "queue") == "queued"
    assert answering.cli.prompts == ["go"]
    answering.cli.finishes()
    await answering.cli.heard()
    await drained(answering.entry)
    for number, line in enumerate(lines, start=1):
        assert answering.cli.prompts == ["go", *lines[:number]]
        assert waiting(answering) == lines[number:]
        await through(answering, line)
    assert not answering.runner.busy
    shown = [line.partition(": ")[2] for line in story(answering) if line.startswith("user")]
    assert shown == ["go", *lines]


@pytest.mark.usefixtures("offers")
async def test_one_that_stops_the_turn_follows_what_was_steered_into_it(answering: Bench) -> None:
    assert await send(answering, "and this") == "steered"
    assert await send(answering, "later", "queue") == "queued"
    asked = asyncio.create_task(send(answering, "/compact now", "interrupt"))
    await until(lambda: answering.cli.interrupts == 1)
    answering.cli.finishes()
    assert (await asked, waiting(answering)) == ("queued", ["/compact now", "later"])
    await through(answering, "and this")
    assert (answering.cli.prompts[-1], waiting(answering)) == ("/compact now", ["later"])
    await through(answering, "/compact now")
    assert (answering.cli.prompts[-1], waiting(answering)) == ("later", [])


@pytest.mark.usefixtures("offers")
async def test_none_waits_for_the_subagents_that_hold_a_turn_open(held: Bench, team: Team) -> None:
    assert await send(held, "/compact one", "queue") == "queued"
    await until(lambda: held.cli.prompts[-1] == "/compact one")
    assert await send(held, "behind", "queue") == "queued"
    assert await send(held, "/compact two", "queue") == "queued"
    await drained(held.entry)
    assert waiting(held) == ["behind", "/compact two"]
    await through(held, "/compact one")
    assert (held.cli.prompts[-1], waiting(held)) == ("behind", ["/compact two"])
    await through(held, "behind")
    assert (held.cli.prompts[-1], waiting(held)) == ("/compact two", [])
    await through(held, "/compact two")
    team.working = False
    await until(lambda: not held.runner.busy)


@pytest.mark.usefixtures("offers")
async def test_a_line_reaches_a_claude_that_had_died_as_it_was_typed(answering: Bench) -> None:
    """Its list went with it."""
    answering.cli.ends(RuntimeError("gone"))
    await until(lambda: answering.runner._down)
    await drained(answering.entry)
    assert await send(answering, "/tidy notes.md") == "sent"
    assert (len(answering.claudes.started), answering.cli.prompts) == (2, ["/tidy notes.md"])


async def test_one_held_in_a_terminal_runs_by_its_name_in_the_device_s_process(
    attach: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The person's own `/tidy` is `/user:tidy` there (A80)."""

    async def told(cli: Cli) -> dict[str, Any]:
        own = {"name": "user:tidy", "description": "(user) Tidy a file", "argumentHint": "[file]"}
        return {"commands": [own]}

    claudes = Claudes()
    monkeypatch.setattr(adapter, "ClaudeSDKClient", claudes)
    monkeypatch.setattr(Cli, "get_server_info", told)
    terminal = await attach(works=True)
    await terminal.send("/tidy notes.md")
    await terminal.leaves("remote")
    entry = terminal.entry
    entry.runner = ClaudeRunner(
        entry.channel, binary="/bin/claude", cwd=str(tmp_path), setting_sources=[]
    )
    await entry.runner.start()
    try:
        await terminal.send("then the tests")
        assert claudes.prompts == [["/user:tidy notes.md"]]
        assert terminal.waiting() == ["then the tests"]
        assert terminal.rows() == [("user_message", "/user:tidy notes.md")]
    finally:
        await entry.runner.close()
