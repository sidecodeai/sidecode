"""What is sent to a Claude Code of the device's while it works (A84, `agents/claude/adapter.py`).

The fake says what 2.1.291 and 2.1.358 say, in their order: a prompt that waits is named behind the
result of a tool, or as the next turn begins. The hub is the real one.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from rc_client import attachments
from rc_client.agents.base import KeepsTurnsOpen, agent_idle
from rc_client.agents.claude import adapter, transcripts, written
from rc_client.agents.claude.adapter import CLOSED, UNANSWERED, UNREAD
from rc_client.errors import RcError
from rc_client.ids import block_uuid
from tests.claude_helpers import (
    AGAIN,
    ENDED,
    GIVING_UP,
    RESTARTING,
    Answers,
    Bench,
    Claudes,
    held_up,
    knows_no_such_request,
    lost,
    newest,
    running,
    too_slow,
    until,
)
from tests.test_claude_subagents import assistant, write_agent

SHOT = {"name": "shot.png", "mime": "image/png", "data_base64": "aGVsbG8="}
SHOWN = {
    "user_message": "user",
    "assistant_text": "claude",
    "notice": "notice",
    "error": "error",
    "turn_started": "started by",
    "turn_completed": "ended",
}


@pytest.fixture
async def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Bench]:
    """A session that nothing goes on in. Its Claude says nothing before a test does."""
    async with running(tmp_path, monkeypatch, Claudes(), steers=True) as built:
        yield built


@pytest.fixture
async def answering(bench: Bench) -> Bench:
    """Claude is at a turn, for `go`."""
    assert await send(bench, "go") == "sent"
    bench.cli.begins()
    bench.cli.takes("go")
    await bench.cli.heard()
    return bench


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Claude that does not react to a Stop or a close is not waited for."""
    limits = [(adapter, "WRITE_TIMEOUT"), (adapter, "DRAIN_TIMEOUT")]
    limits += [(written, "RECALL_TIMEOUT"), (written, "STOP_TIMEOUT")]
    for owner, limit in limits:
        monkeypatch.setattr(owner, limit, 0.01)


class Team:
    """The subagents of the session, by what their transcripts would say."""

    def __init__(self) -> None:
        self.working = True
        self.looks = 0
        self.meanwhile: Callable[[], Awaitable[Any]] | None = None

    async def look(self) -> bool:
        working = self.working
        self.looks += 1
        if self.meanwhile is not None:
            await self.meanwhile()
        return working


@pytest.fixture
def team(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> Team:
    team = Team()
    monkeypatch.setattr(bench.runner, "_subagents_working", team.look)
    monkeypatch.setattr(adapter, "SUBAGENT_POLL_S", 0.01)
    return team


@pytest.fixture
async def held(team: Team, answering: Bench) -> Bench:
    """Claude has answered `go`, and its subagents keep the turn open."""
    answering.cli.finishes()
    await answering.cli.heard()
    assert answering.runner.busy
    return answering


async def send(bench: Bench, text: str, mode: str = "auto", **params: Any) -> str:
    frame = {"session_id": "s1", "id": f"id of {text}", "text": text, "mode": mode, **params}
    accepted: str = (await bench.hub.send(frame))["accepted"]
    return accepted


def events(bench: Bench, *kinds: str) -> list[dict[str, Any]]:
    found = (frame.get("event") or {} for frame in bench.device.frames)
    return [event for event in found if event.get("kind") in kinds]


def story(bench: Bench) -> list[str]:
    """The conversation as an app sees it, a line for each event."""
    lines = []
    for event in events(bench, *SHOWN):
        said = next(
            str(event[key])
            for key in ("trigger", "stop_reason", "message", "text")
            if event.get(key) is not None
        )
        lines.append(f"{SHOWN[event['kind']]}: {said}")
    return lines


def stored_files() -> list[Path]:
    folder = attachments.state_root() / "s1"
    return list(folder.rglob("*.png")) if folder.is_dir() else []


def told_idle(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Whether the turn was still open, for each time the queue was told to go on."""
    told: list[bool] = []

    async def on_turn_end() -> None:
        told.append(bench.runner.busy)

    monkeypatch.setattr(bench.runner, "_on_turn_end", on_turn_end)
    return told


# ------------------------------------------------------------- where a message stands


async def test_a_message_stands_where_claude_took_it(answering: Bench) -> None:
    cli = answering.cli

    assert await send(answering, "b") == "steered"
    cli.says("before")
    await cli.heard()
    assert cli.prompts == ["go", "b"], "Claude has it at once"
    assert "user: b" not in story(answering)
    cli.takes("b")
    cli.says("after")
    cli.finishes()
    await cli.heard()

    assert story(answering) == [
        "user: go",
        "started by: remote",
        "claude: before",
        "user: b",
        "claude: after",
        "ended: completed",
    ]
    assert not answering.runner.busy


async def test_what_was_streamed_before_a_message_stands_above_it(answering: Bench) -> None:
    await send(answering, "b")
    await answering.entry.channel.emit_delta("assistant_text", "a1", "half a ")

    answering.cli.takes("b")
    await answering.cli.heard()

    streamed, taken = events(answering, "assistant_text", "user_message")[-2:]
    assert (streamed["kind"], streamed["delta"]) == ("assistant_text", "half a ")
    assert taken["text"] == "b"


async def test_a_message_keeps_the_persons_words_its_files_and_its_id(answering: Bench) -> None:
    assert await send(answering, "look", attachments=[SHOT]) == "steered"
    [_, prompt] = answering.cli.prompts
    [stored] = stored_files()
    assert str(stored) in prompt

    answering.cli.takes(prompt, read=f"another\n{prompt}")
    await answering.cli.heard()

    message = events(answering, "user_message")[-1]
    assert message["text"] == "look"
    assert message["attachments"] == [{"name": "shot.png", "mime": "image/png", "size": 5}]
    assert (message["source"], message["block_id"]) == ("remote", block_uuid("id of look"))
    assert stored_files() == [stored]


# ------------------------------------------------------------- the next turn


async def test_what_the_turn_has_left_is_the_next_one(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli, publish = answering.cli, answering.entry.channel._publish
    free = []

    async def watched(frame: dict[str, Any]) -> None:
        free.append(not answering.runner.busy)
        await publish(frame)

    answering.entry.channel._publish = watched
    asking = held_up(monkeypatch, cli, "get_context_usage")
    for text in ("b", "c", "d"):
        assert await send(answering, text) == "steered"
    cli.says("the answer")
    cli.finishes()
    # All but the last are named before the turn begins.
    cli.takes("b")
    cli.takes("c")
    cli.begins()
    cli.takes("d", read="b\nc\nd")
    await cli.heard()

    assert story(answering)[2:] == [
        "claude: the answer",
        "ended: completed",
        "started by: remote",
        "user: b",
        "user: c",
        "user: d",
    ]
    assert not any(free)
    assert not asking.reached.is_set(), "nor was Claude asked anything between the two"
    asking.opened.set()
    cli.finishes()
    await cli.heard()
    assert story(answering)[8:] == ["ended: completed"], "one turn answers them all"
    assert not answering.runner.busy


async def test_the_queue_waits_until_claude_has_nothing_left(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = told_idle(answering, monkeypatch)
    await send(answering, "b")

    answering.cli.finishes()
    await answering.cli.heard()
    assert (told, agent_idle(answering.runner)) == ([], False)

    answering.cli.begins()
    answering.cli.takes("b")
    answering.cli.finishes()
    await answering.cli.heard()
    assert (told, agent_idle(answering.runner)) == ([False], True)


async def test_a_message_during_the_last_look_at_the_turn_is_the_next_one(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The result is in, and the device asks how full the context is."""
    asking = held_up(monkeypatch, answering.cli, "get_context_usage")
    answering.cli.finishes()
    await asking.reached.wait()

    assert await send(answering, "b") == "steered"
    asking.opened.set()
    answering.cli.begins()
    answering.cli.takes("b")
    await answering.cli.heard()

    assert story(answering)[2:] == ["ended: completed", "started by: remote", "user: b"]


async def test_a_usage_limit_ends_the_turn_and_not_what_waits(answering: Bench) -> None:
    await send(answering, "b")

    answering.cli.finishes(is_error=True, api_error_status=429, result="limit reached")
    await answering.cli.heard()

    [ended] = events(answering, "turn_completed")
    assert (ended["stop_reason"], "limit" in ended) == ("error", True)
    assert answering.runner.busy


async def test_the_next_turn_starts_with_nothing_of_the_last(answering: Bench) -> None:
    failed: dict[str, Any] = {"is_error": True, "result": "overloaded"}
    await send(answering, "b")
    answering.cli.finishes(**failed)
    answering.cli.begins()
    answering.cli.takes("b")
    answering.cli.finishes(**failed)
    await answering.cli.heard()

    assert story(answering)[2:] == [
        "error: overloaded",
        "ended: error",
        "started by: remote",
        "user: b",
        "error: overloaded",
        "ended: error",
    ]


# ------------------------------------------------------------- turns Claude begins by itself


async def test_a_turn_claude_begins_by_itself_is_a_turn(bench: Bench) -> None:
    bench.cli.begins(by_itself=True)
    bench.cli.says("the build is done")
    await bench.cli.heard()
    assert bench.runner.busy
    bench.cli.finishes(by_itself=True)
    await bench.cli.heard()

    assert story(bench) == [
        "started by: agent",
        "claude: the build is done",
        "ended: completed",
    ]
    assert not bench.runner.busy


async def test_a_turn_does_not_end_before_its_own_message_was_taken(bench: Bench) -> None:
    """Claude was at something of its own as the message came, and has a result for that first."""
    cli = bench.cli
    await send(bench, "go")
    cli.begins(by_itself=True)
    cli.says("the build is done")
    cli.finishes(by_itself=True, duration_ms=1234)
    await cli.heard()
    assert bench.runner.busy
    cli.begins()
    cli.takes("go")
    cli.says("hello")
    cli.finishes(duration_ms=1234)
    await cli.heard()

    assert story(bench) == [
        "user: go",
        "started by: remote",
        "claude: the build is done",
        "claude: hello",
        "ended: completed",
    ]
    [ended] = events(bench, "turn_completed")
    assert ended["duration_ms"] != 1234, "the whole turn is measured, not its last part"


async def test_a_message_that_meets_a_turn_of_claudes_own_goes_into_it(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No turn ran as the message was accepted, and one does as it is written."""
    make_ready = bench.runner._make_ready

    async def meanwhile() -> None:
        await make_ready()
        bench.cli.begins(by_itself=True)
        await bench.cli.heard()

    monkeypatch.setattr(bench.runner, "_make_ready", meanwhile)
    assert await send(bench, "go") == "sent"
    bench.cli.finishes(by_itself=True)
    bench.cli.begins()
    bench.cli.takes("go")
    await bench.cli.heard()
    assert story(bench) == ["user: go", "started by: agent"]
    bench.cli.finishes()
    await bench.cli.heard()

    assert story(bench)[2:] == ["ended: completed"]
    assert not bench.runner.busy


# ------------------------------------------------------------- a turn held for subagents


async def test_a_message_goes_into_a_turn_that_only_subagents_hold_open(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, told = held.runner, told_idle(held, monkeypatch)
    assert isinstance(runner, KeepsTurnsOpen)
    assert agent_idle(runner)

    await runner.send("b", block_id="r2")
    assert not agent_idle(runner)
    assert story(held)[-1] == "user: b", "shown at once"

    held.cli.begins()
    held.cli.takes("b")
    held.cli.says("the answer")
    held.cli.finishes()
    await held.cli.heard()
    assert agent_idle(runner)
    assert told == [True], "the queue goes on in the open turn"

    team.working = False
    await until(lambda: not runner.busy)
    assert story(held) == [
        "user: go",
        "started by: remote",
        "user: b",
        "claude: the answer",
        "ended: completed",
    ]
    assert told == [True, False]


async def test_the_queue_goes_on_as_soon_as_the_turn_is_held(
    team: Team, answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = told_idle(answering, monkeypatch)

    answering.cli.finishes()
    await answering.cli.heard()

    assert told == [True]


async def test_a_turn_is_not_held_while_a_message_waits(team: Team, answering: Bench) -> None:
    """The next turn answers it, and waits for the subagents in its place."""
    await send(answering, "b")

    answering.cli.finishes()
    answering.cli.begins()
    answering.cli.takes("b")
    answering.cli.finishes()
    await answering.cli.heard()

    assert story(answering)[2:] == ["ended: completed", "started by: remote", "user: b"]
    assert answering.runner.busy and answering.runner.agent_idle


async def test_the_report_on_the_last_subagent_belongs_to_the_turn(held: Bench, team: Team) -> None:
    team.working, seen = False, team.looks
    await until(lambda: team.looks > seen)
    held.cli.begins(by_itself=True)
    held.cli.says("half of the report")
    await held.cli.heard()
    seen = team.looks
    await until(lambda: team.looks > seen + 3)
    assert held.runner.busy, "Claude is in the middle of it"

    held.cli.says("the rest")
    held.cli.finishes(by_itself=True)
    held.cli.is_now("idle")
    await until(lambda: not held.runner.busy)

    assert story(held)[1:] == [
        "started by: remote",
        "claude: half of the report",
        "claude: the rest",
        "ended: completed",
    ]


async def test_a_held_turn_ends_without_a_report(held: Bench, team: Team) -> None:
    team.working = False
    await until(lambda: not held.runner.busy)
    assert story(held)[-1] == "ended: completed"


async def test_claudes_word_that_it_is_idle_ends_a_held_turn_at_once(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter, "SUBAGENT_POLL_S", 60.0)
    seen = team.looks
    await until(lambda: team.looks > seen)

    team.working = False
    held.cli.is_now("idle")

    await until(lambda: not held.runner.busy)


async def test_that_word_does_not_count_from_before_the_subagents_were_done(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    held.cli.is_now("idle")
    await held.cli.heard()
    seen = team.looks
    await until(lambda: team.looks > seen + 1)

    monkeypatch.setattr(adapter, "SUBAGENT_POLL_S", 60.0)
    team.working, seen = False, team.looks
    await until(lambda: team.looks > seen)
    await asyncio.sleep(0.01)

    assert held.runner.busy, "Claude has a moment to begin its report"


async def test_no_turn_is_held_for_the_subagents_of_a_claude_that_is_gone(
    answering: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They ended with it, and nothing in their transcripts says so."""
    monkeypatch.setattr(transcripts, "PROJECTS_DIR", tmp_path)
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / "s1.jsonl").touch()
    write_agent(tmp_path / "repo" / "s1" / "subagents", "agent-1", [assistant("tool_use")])
    answering.cli.finishes()
    await answering.cli.heard()
    assert answering.runner._hold is not None

    answering.cli.ends(RuntimeError("exit code 137"))
    await until(lambda: not answering.runner.busy)
    await send(answering, "on")
    answering.cli.begins()
    answering.cli.takes("on")
    answering.cli.finishes()
    await answering.cli.heard()

    assert story(answering)[-1] == "ended: completed"
    assert not answering.runner.busy


async def test_a_held_turn_ends_once_with_a_message_that_claude_never_named(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its line is drawn with the result of its turn, and that may take a moment."""
    cli = held.cli
    cli.begins(by_itself=True)
    await cli.heard()
    assert await send(held, "/help me") == "steered"
    cli.finishes(by_itself=True)
    cli.begins()
    await cli.heard()
    drawing = held_up(monkeypatch, held.entry.channel, "emit")
    team.working = False
    cli.finishes(num_turns=0)
    await drawing.reached.wait()
    seen = team.looks
    await until(lambda: team.looks > seen + 3)
    drawing.opened.set()
    await until(lambda: not held.runner.busy)
    await cli.heard()

    assert story(held)[2:] == ["user: /help me", "ended: completed"]


async def test_a_message_can_come_as_a_held_turn_is_about_to_end(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    asking = held_up(monkeypatch, held.cli, "get_context_usage")
    team.working = False
    await asking.reached.wait()
    await held.runner.send("b", block_id="r2")
    asking.opened.set()
    held.cli.begins()
    held.cli.takes("b")
    held.cli.says("the answer")
    held.cli.finishes()
    held.cli.is_now("idle")
    await until(lambda: not held.runner.busy)

    assert story(held)[1:] == [
        "started by: remote",
        "user: b",
        "claude: the answer",
        "ended: completed",
    ]


async def test_nothing_of_the_next_turn_is_shown_before_the_last_has_ended(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The end of a held turn is not the pump's doing, which reads on meanwhile."""
    ending = held_up(monkeypatch, held.entry.channel, "end_turn")
    team.working = False
    await ending.reached.wait()
    held.cli.begins(by_itself=True)
    held.cli.says("one more thing")
    await asyncio.sleep(0.01)
    ending.opened.set()
    await held.cli.heard()

    assert story(held)[2:] == [
        "ended: completed",
        "started by: agent",
        "claude: one more thing",
    ]


async def test_what_claude_says_as_the_next_turn_opens_belongs_to_that_one(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    ending = held_up(monkeypatch, held.entry.channel, "end_turn")
    opening = held_up(monkeypatch, held.entry.channel, "begin_turn")
    team.working = False
    await ending.reached.wait()
    assert await send(held, "b") == "steered"
    ending.opened.set()
    await opening.reached.wait()
    held.cli.begins()
    held.cli.takes("b")
    held.cli.finishes()
    await asyncio.sleep(0.01)
    opening.opened.set()
    await held.cli.heard()

    assert story(held)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        "ended: completed",
    ]


# ------------------------------------------------------------- Stop


async def test_a_stop_ends_the_turn_and_not_what_waits(answering: Bench) -> None:
    await send(answering, "b")
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: answering.cli.interrupts == 1)
    answering.cli.finishes(subtype="error_during_execution", is_error=True)

    async with asyncio.timeout(1):
        assert await stopping
    assert answering.cli.recalled == []
    assert answering.runner.busy, "Claude goes on with what it had not taken"
    answering.cli.begins()
    answering.cli.takes("b")
    answering.cli.finishes()
    await answering.cli.heard()

    assert story(answering)[2:] == [
        "ended: interrupted",
        "started by: remote",
        "user: b",
        "ended: completed",
    ]


async def test_a_message_that_stops_the_turn_follows_what_waits(answering: Bench) -> None:
    cli = answering.cli
    await send(answering, "b")
    sending = asyncio.create_task(send(answering, "c", mode="interrupt"))
    await until(lambda: cli.interrupts == 1)
    cli.finishes(subtype="error_during_execution", is_error=True)
    await sending
    assert cli.prompts == ["go", "b", "c"]
    cli.begins()
    cli.takes("b")
    cli.finishes()
    cli.begins()
    cli.takes("c")
    cli.finishes()
    await cli.heard()

    assert story(answering)[2:] == [
        "ended: interrupted",
        "started by: remote",
        "user: b",
        "ended: completed",
        "started by: remote",
        "user: c",
        "ended: completed",
    ]


async def test_a_stop_as_the_turn_ends_is_not_for_the_next_one(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    asking = held_up(monkeypatch, answering.cli, "get_context_usage")
    answering.cli.finishes()
    await asking.reached.wait()
    await send(answering, "b")
    stopping = asyncio.create_task(answering.runner.interrupt())
    await asyncio.sleep(0)
    asking.opened.set()

    assert await stopping
    assert answering.cli.interrupts == 0
    assert answering.runner.busy
    assert answering.entry.session.state_detail is None


async def test_nor_is_one_that_the_result_overtakes(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    await send(answering, "b")
    telling = held_up(monkeypatch, answering.entry.channel, "publish_summary")
    stopping = asyncio.create_task(answering.runner.interrupt())
    await telling.reached.wait()
    answering.cli.finishes()
    await answering.cli.heard()
    telling.opened.set()

    assert await stopping
    assert answering.cli.interrupts == 0
    assert story(answering)[2:] == ["ended: interrupted", "started by: remote"]


async def test_a_stop_as_the_next_turn_opens_is_for_that_one(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = answering.cli
    opening = held_up(monkeypatch, answering.entry.channel, "begin_turn")
    await send(answering, "b")
    cli.finishes()
    await opening.reached.wait()
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: cli.interrupts == 1)
    opening.opened.set()
    cli.begins()
    cli.takes("b")
    cli.finishes(subtype="error_during_execution", is_error=True)

    async with asyncio.timeout(1):
        assert await stopping
    assert story(answering)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        "ended: interrupted",
    ]


async def test_two_stops_are_each_for_its_own_turn(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One comes as the last turn ends, and one as the next opens."""
    cli, channel = held.cli, held.entry.channel
    ending = held_up(monkeypatch, channel, "end_turn")
    opening = held_up(monkeypatch, channel, "begin_turn")
    team.working = False
    await ending.reached.wait()
    assert await send(held, "b") == "steered"
    first = asyncio.create_task(held.runner.interrupt())
    await asyncio.sleep(0)
    ending.opened.set()
    await opening.reached.wait()
    second = asyncio.create_task(held.runner.interrupt())
    await until(lambda: cli.interrupts == 1)
    assert not first.done()
    opening.opened.set()

    async with asyncio.timeout(1):
        assert await first
    assert not second.done(), "Claude is still at the next turn"
    cli.begins()
    cli.finishes(subtype="error_during_execution", is_error=True)
    async with asyncio.timeout(1):
        assert await second
    assert story(held)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        "ended: interrupted",
    ]


async def test_a_stop_that_claude_does_not_survive_is_not_for_the_next_turn(
    answering: Bench,
) -> None:
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: answering.cli.interrupts == 1)
    answering.cli.ends(RuntimeError("exit code 137"))
    assert await stopping

    await send(answering, "on")
    answering.cli.begins()
    answering.cli.takes("on")
    answering.cli.finishes()
    await answering.cli.heard()

    assert story(answering)[-1] == "ended: completed"


async def test_a_stop_that_meets_the_next_turn_after_all_stopped_that(answering: Bench) -> None:
    """It was on its way to Claude as that had finished one turn and begun another."""
    await send(answering, "b")
    answering.cli.finishes()
    answering.cli.begins()
    answering.cli.takes("b")
    answering.cli.finishes(
        subtype="error_during_execution", is_error=True, terminal_reason="aborted_streaming"
    )
    await answering.cli.heard()

    assert story(answering)[-1] == "ended: interrupted"


async def test_a_second_stop_waits_for_the_first(answering: Bench) -> None:
    """Told again, Claude could be at what waited by then, and would stop that too."""
    cli = answering.cli
    await send(answering, "b")
    stopping = [asyncio.create_task(answering.runner.interrupt()) for _ in range(2)]
    await until(lambda: cli.interrupts > 0)
    await asyncio.sleep(0.01)
    assert cli.interrupts == 1
    cli.finishes(subtype="error_during_execution", is_error=True)

    async with asyncio.timeout(1):
        assert await asyncio.gather(*stopping) == [True, True]
    assert story(answering)[2:] == ["ended: interrupted", "started by: remote"]


async def test_a_close_as_the_turn_is_stopped_is_for_what_waits_as_well(answering: Bench) -> None:
    cli = answering.cli
    await send(answering, "b")
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: cli.interrupts == 1)
    closing = asyncio.create_task(answering.hub.archive({"session_id": "s1", "archived": True}))
    await until(lambda: cli.interrupts == 2)
    assert cli.recalled == ["b"]
    cli.finishes(subtype="error_during_execution", is_error=True)

    async with asyncio.timeout(1):
        await asyncio.gather(stopping, closing)
    assert story(answering)[2:] == ["user: b", f"notice: {UNREAD}", "ended: interrupted"]


async def test_a_stop_as_the_limit_ends_the_turn_leaves_that_the_reason(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The session goes on by itself once the limit resets (A35)."""
    asking = held_up(monkeypatch, answering.runner, "_context_usage")
    answering.cli.finishes(is_error=True, api_error_status=429, result="limit reached")
    await asking.reached.wait()
    stopping = asyncio.create_task(answering.runner.interrupt())
    await asyncio.sleep(0.01)
    asking.opened.set()

    assert await stopping
    [ended] = events(answering, "turn_completed")
    assert (ended["stop_reason"], "limit" in ended) == ("error", True)


async def test_a_claude_that_answers_no_stop_is_not_waited_for_long(
    answering: Bench, quick: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It hangs, or was closed as it was told, and the next message waits for this one."""

    async def unanswered(request: dict[str, Any], timeout: float = 60.0) -> dict[str, Any]:
        await asyncio.sleep(timeout)
        raise too_slow(request["subtype"])

    monkeypatch.setattr(answering.cli._query, "_send_control_request", unanswered)

    async with asyncio.timeout(1):
        assert await answering.runner.interrupt()
    assert story(answering)[2:] == [f"notice: {GIVING_UP}", "ended: interrupted"]


async def test_a_stop_goes_past_a_message_that_claude_does_not_read(
    answering: Bench, quick: None
) -> None:
    """Claude hangs with a full pipe, and what is written after the message hangs behind it."""
    answering.cli.hangs = True
    sending = asyncio.create_task(send(answering, "b"))
    await until(lambda: answering.cli.unread == 1)

    async with asyncio.timeout(1):
        assert await answering.runner.interrupt()
        assert await sending == "steered"
    assert story(answering)[2:] == [
        f"notice: {GIVING_UP}",
        "user: b",
        f"notice: {UNANSWERED}",
        "ended: interrupted",
    ]
    assert await send(answering, "on") == "sent"
    assert answering.claudes.prompts == [["go"], ["on"]]


async def test_a_turn_whose_own_message_claude_does_not_read_can_be_stopped(
    bench: Bench, quick: None
) -> None:
    bench.cli.hangs = True
    sending = asyncio.create_task(send(bench, "b"))
    await until(lambda: bench.cli.unread == 1)

    async with asyncio.timeout(1):
        assert await bench.runner.interrupt()
        assert await sending == "sent"
    assert story(bench) == [
        "user: b",
        "started by: remote",
        f"notice: {GIVING_UP}",
        f"notice: {UNANSWERED}",
        "ended: interrupted",
    ]


async def test_a_stop_reaches_a_claude_that_is_slow_to_read(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is written behind the message that hangs, and Claude need not be started again."""
    cli = answering.cli
    monkeypatch.setattr(adapter, "WRITE_TIMEOUT", 0.01)
    writing = held_up(monkeypatch, cli, "query")
    sending = asyncio.create_task(send(answering, "b"))
    await writing.reached.wait()
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: cli.interrupts == 1)
    writing.opened.set()
    assert await sending == "steered"
    cli.finishes(subtype="error_during_execution", is_error=True)

    async with asyncio.timeout(1):
        assert await stopping
    assert story(answering)[2:] == ["ended: interrupted", "started by: remote"]
    assert len(answering.claudes.started) == 1


async def test_a_close_goes_past_a_message_that_claude_does_not_read(
    answering: Bench, quick: None
) -> None:
    answering.cli.hangs = True
    sending = asyncio.create_task(send(answering, "b"))
    await until(lambda: answering.cli.unread == 1)

    async with asyncio.timeout(1):
        await answering.runner.close()
        assert await sending == "steered"
    assert story(answering)[2:] == ["user: b", f"notice: {UNANSWERED}"]


async def test_a_turn_that_is_ending_as_a_stop_gives_up_costs_no_claude(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its result was in time. What is asked after that was not."""
    monkeypatch.setattr(adapter, "DRAIN_TIMEOUT", 0.01)
    asking = held_up(monkeypatch, answering.runner, "_context_usage")
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: answering.cli.interrupts == 1)
    answering.cli.finishes(subtype="error_during_execution", is_error=True)
    await asking.reached.wait()
    await asyncio.sleep(0.03)
    asking.opened.set()

    assert await stopping
    assert len(answering.claudes.started) == 1
    assert story(answering)[2:] == ["ended: interrupted"]


async def test_a_result_that_comes_as_a_stop_gives_up_counts(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The computer was busy, and both are due once it is not."""
    monkeypatch.setattr(adapter, "DRAIN_TIMEOUT", 0.02)
    await send(answering, "b")
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: answering.cli.interrupts == 1)
    await asyncio.sleep(0)
    answering.cli.finishes(subtype="error_during_execution", is_error=True)
    time.sleep(0.03)

    assert await stopping
    assert len(answering.claudes.started) == 1, "Claude goes on with b"
    assert story(answering)[2:] == ["ended: interrupted", "started by: remote"]


async def test_a_stop_that_a_standstill_of_the_computer_meets_costs_no_claude(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its time is up as the computer goes on, and the result is still to be read."""
    cli, loop = answering.cli, asyncio.get_running_loop()
    await send(answering, "b")
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: cli.interrupts == 1)
    await asyncio.sleep(0.01)
    clock = loop.time
    monkeypatch.setattr(loop, "time", lambda: clock() + 220.0)
    await asyncio.sleep(0.05)
    cli.finishes(subtype="error_during_execution", is_error=True)
    cli.begins()
    cli.takes("b")
    cli.finishes()

    assert await stopping
    await cli.heard()
    assert len(answering.claudes.started) == 1
    assert story(answering)[2:] == [
        "ended: interrupted",
        "started by: remote",
        "user: b",
        "ended: completed",
    ]


async def test_a_stop_after_claude_has_ended_leaves_it_at_that(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The files of what waited go meanwhile, which takes a moment."""
    await send(answering, "b", attachments=[SHOT])
    dropping = held_up(monkeypatch, adapter, "drop")
    answering.cli.ends(RuntimeError("exit code 137"))
    await dropping.reached.wait()
    stopping = asyncio.create_task(answering.runner.interrupt())
    await asyncio.sleep(0.01)
    assert not stopping.done()
    dropping.opened.set()

    async with asyncio.timeout(1):
        assert await stopping
    session = answering.entry.session
    assert (session.state, session.state_detail) == ("error", "agent connection lost")


async def test_a_stop_ends_a_held_turn_that_claude_is_idle_in(held: Bench) -> None:
    async with asyncio.timeout(1):
        assert await held.runner.interrupt()

    assert held.cli.interrupts == 0
    assert story(held)[-1] == "ended: interrupted"
    assert not held.runner.busy


async def test_two_stops_end_a_held_turn_once(held: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    ending = held_up(monkeypatch, held.entry.channel, "end_turn")
    stopping = [asyncio.create_task(held.runner.interrupt()) for _ in range(2)]
    await ending.reached.wait()
    await asyncio.sleep(0.01)
    ending.opened.set()

    assert await asyncio.gather(*stopping) == [True, True]
    assert story(held)[2:] == ["ended: interrupted"]


async def test_the_slower_of_two_stops_changes_nothing(
    held: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    slower = held_up(monkeypatch, held.runner, "_stop_hold")
    stopping = asyncio.create_task(held.runner.interrupt())
    await slower.reached.wait()
    assert await held.runner.interrupt()
    slower.opened.set()

    assert await stopping
    assert story(held)[2:] == ["ended: interrupted"]
    assert (held.entry.session.state, held.entry.session.state_detail) == ("idle", None)


async def test_a_stop_of_a_held_turn_ends_with_the_session(
    held: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The device lets go of the session while the Stop asks how full the context is."""
    asking = held_up(monkeypatch, held.cli, "get_context_usage")
    stopping = asyncio.create_task(held.runner.interrupt())
    await asking.reached.wait()
    await held.runner.close()
    asking.opened.set()

    assert await stopping
    assert len(story(held)) == 2


async def test_a_stop_of_a_held_turn_leaves_out_the_usage_limit(
    team: Team, answering: Bench
) -> None:
    answering.cli.finishes(is_error=True, api_error_status=429, result="limit reached")
    await answering.cli.heard()

    assert await answering.runner.interrupt()

    [ended] = events(answering, "turn_completed")
    assert (ended["stop_reason"], "limit" in ended) == ("interrupted", False)


async def test_a_stop_reaches_claude_where_it_works_in_a_held_turn(held: Bench) -> None:
    held.cli.begins(by_itself=True)
    held.cli.says("half of it")
    await held.cli.heard()

    stopping = asyncio.create_task(held.runner.interrupt())
    await until(lambda: held.cli.interrupts == 1)
    held.cli.finishes(by_itself=True, subtype="error_during_execution", is_error=True)

    async with asyncio.timeout(1):
        assert await stopping, "the subagents are not waited for"
    assert story(held)[-1] == "ended: interrupted"
    assert not held.runner.busy


@pytest.mark.parametrize("reports", [False, True])
async def test_a_stop_right_behind_a_message_leaves_that_to_the_next_turn(
    held: Bench, team: Team, reports: bool
) -> None:
    """Claude, which is idle in a held turn, has not begun with it and heeds no Stop for it.

    Where it had begun a report by itself, which nobody could know yet, the Stop ends that one.
    """
    cli = held.cli
    assert await send(held, "b") == "sent"
    async with asyncio.timeout(1):
        assert await held.runner.interrupt()
    assert (cli.interrupts, cli.queued, held.runner.busy) == (1, ["b"], True)

    team.working = False
    if reports:
        cli.begins(by_itself=True)
        cli.finishes(
            by_itself=True,
            subtype="error_during_execution",
            is_error=True,
            terminal_reason="aborted_streaming",
        )
    cli.begins()
    cli.takes("b")
    cli.finishes()
    await cli.heard()
    assert story(held)[2:] == [
        "user: b",
        "ended: interrupted",
        "started by: remote",
        "ended: completed",
    ]


async def test_a_stop_while_a_hook_looks_at_such_a_message_is_for_that(held: Bench) -> None:
    """Claude says nothing of it before the hook is done, except that it waits no more."""
    cli = held.cli
    await send(held, "b")
    cli.looks_at("b")
    stopping = asyncio.create_task(held.runner.interrupt())
    await until(lambda: cli.interrupts == 1)
    await asyncio.sleep(0.01)
    assert not stopping.done()

    cli.begins()
    cli.finishes(subtype="error_during_execution", is_error=True, num_turns=0)
    async with asyncio.timeout(1):
        assert await stopping
    assert story(held)[2:] == ["user: b", "ended: interrupted"]
    assert not held.runner.busy


@pytest.mark.parametrize("opens", [True, False], ids=["opening", "held"])
async def test_a_stop_does_not_overtake_a_message(
    bench: Bench, team: Team, monkeypatch: pytest.MonkeyPatch, opens: bool
) -> None:
    """One that Claude read first would be used up on nothing, and the turn would go on."""
    cli = bench.cli
    if not opens:
        await send(bench, "go")
        cli.takes("go")
        cli.finishes()
        await cli.heard()
    before = len(story(bench))
    bench.claudes.eager = True
    writing = held_up(monkeypatch, cli, "query")
    sending = asyncio.create_task(send(bench, "b"))
    await writing.reached.wait()
    stopping = asyncio.create_task(bench.runner.interrupt())
    await asyncio.sleep(0.01)
    assert cli.interrupts == 0
    writing.opened.set()

    assert await sending == "sent"
    await until(lambda: cli.interrupts == 1)
    cli.finishes(subtype="error_during_execution", is_error=True)
    async with asyncio.timeout(1):
        assert await stopping
    begun = ["started by: remote"] if opens else []
    assert story(bench)[before:] == ["user: b", *begun, "ended: interrupted"]
    assert not bench.runner.busy


async def test_a_stop_right_behind_an_opening_message_is_for_that(bench: Bench) -> None:
    """Claude says that the message waits on, and gives up on it all the same."""
    cli = bench.cli
    await send(bench, "b")
    stopping = asyncio.create_task(bench.runner.interrupt())
    await until(lambda: cli.interrupts == 1)
    await asyncio.sleep(0.01)
    assert (cli.queued, stopping.done()) == (["b"], False)

    cli.begins()
    cli.finishes(subtype="error_during_execution", is_error=True, num_turns=0)
    async with asyncio.timeout(1):
        assert await stopping
    assert story(bench) == ["user: b", "started by: remote", "ended: interrupted"]


async def test_a_stop_that_claude_is_quicker_than_leaves_the_next_turn_alone(
    held: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What it stops is a report that Claude had begun by itself, unseen as yet."""
    cli = held.cli
    await send(held, "b")
    answer = held_up(monkeypatch, cli, "interrupt")
    stopping = asyncio.create_task(held.runner.interrupt())
    await answer.reached.wait()
    cli.begins(by_itself=True)
    cli.finishes(by_itself=True, subtype="error_during_execution", is_error=True)
    await cli.heard()
    answer.opened.set()

    async with asyncio.timeout(1):
        assert await stopping
    assert story(held)[2:] == ["user: b", "ended: interrupted", "started by: remote"]
    assert held.runner.busy


async def test_a_stop_while_the_subagents_are_looked_for_ends_the_turn(
    team: Team, answering: Bench
) -> None:
    looking, found = asyncio.Event(), asyncio.Event()

    async def slowly() -> None:
        looking.set()
        await found.wait()

    team.meanwhile = slowly
    answering.cli.finishes()
    await looking.wait()
    stopping = asyncio.create_task(answering.runner.interrupt())
    await asyncio.sleep(0)
    found.set()

    async with asyncio.timeout(1):
        assert await stopping
    assert story(answering)[2:] == ["ended: interrupted"]


async def test_a_stop_refuses_what_claude_asks_with_a_message_waiting(answering: Bench) -> None:
    await send(answering, "b")
    context: Any = type("Context", (), {"title": None})()
    asking = asyncio.create_task(
        answering.runner._can_use_tool("Bash", {"command": "make"}, context)
    )
    await until(lambda: answering.entry.session.state == "needs_approval")

    stopping = asyncio.create_task(answering.runner.interrupt())
    decision = await asking
    answering.cli.finishes(subtype="error_during_execution", is_error=True)

    assert decision.behavior == "deny"
    assert await stopping


# ------------------------------------------------------------- when it cannot be handed over


@pytest.mark.parametrize("state", ["_down", "_interrupting", "_closed", "closing"])
async def test_a_message_waits_in_the_queue_where_claude_cannot_be_handed_it(
    answering: Bench, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    """It says so before the files are written, and after."""
    runner = answering.runner
    owner = answering.entry.channel if state == "closing" else runner
    monkeypatch.setattr(owner, state, True)
    assert not await runner.steer("b", "r2")
    monkeypatch.setattr(owner, state, False)

    async def meanwhile(*args: Any) -> Any:
        files = await attachments.store(*args)
        assert stored_files()
        monkeypatch.setattr(owner, state, True)
        return files

    monkeypatch.setattr(adapter, "store", meanwhile)
    assert not await runner.steer_with_attachments("b", [SHOT], "r2")
    monkeypatch.setattr(owner, state, False)

    assert answering.cli.prompts == ["go"]
    assert stored_files() == []


async def test_a_message_that_cannot_be_written_waits_in_the_queue(answering: Bench) -> None:
    answering.cli.broken = True

    assert await send(answering, "b", attachments=[SHOT]) == "queued"

    assert stored_files() == []
    answering.cli.finishes()
    await answering.cli.heard()
    assert "ended: completed" in story(answering), "nothing is left to wait for"


async def test_an_older_claude_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with running(tmp_path, monkeypatch, Claudes(), steers=False) as bench:
        assert not bench.runner.supports_steer
        assert await send(bench, "go") == "sent"
        assert await send(bench, "b") == "queued"
        assert (bench.cli.prompts, bench.cli.names) == (["go"], {})
        options = bench.cli.options
        assert options.extra_args == {}
        assert "CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS" not in options.env


async def test_a_turn_of_its_own_ends_in_an_older_claude_as_it_did(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with running(tmp_path, monkeypatch, Claudes(), steers=False) as bench:
        await send(bench, "go")
        stopping = asyncio.create_task(bench.runner.interrupt())
        await until(lambda: bench.cli.interrupts == 1)
        bench.cli.finishes(subtype="error_during_execution", is_error=True)
        assert await stopping
        bench.cli.says("the build is done")
        bench.cli.finishes(by_itself=True)
        await bench.cli.heard()

        assert story(bench)[2:] == [
            "ended: interrupted",
            "claude: the build is done",
            "ended: completed",
        ]


async def test_a_newer_one_is_asked_to_say_what_it_takes(bench: Bench) -> None:
    assert bench.runner.supports_steer
    options = bench.cli.options
    assert options.extra_args == {"replay-user-messages": None}
    assert options.env["CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS"] == "1"


# ------------------------------------------------------------- the effort level


async def test_a_message_takes_a_new_level_with_it(answering: Bench) -> None:
    await answering.set_effort("low")
    await send(answering, "b")
    assert (answering.cli.level, answering.cli.prompts) == ("low", ["go", "b"])


async def test_a_message_into_an_open_turn_starts_no_claude_again(answering: Bench) -> None:
    answering.claudes.answers = knows_no_such_request
    await answering.set_effort("low")

    assert await send(answering, "b") == "steered"
    answering.cli.takes("b")
    answering.cli.finishes()
    await answering.cli.heard()
    assert [cli.level for cli in answering.claudes.started] == ["high"]

    await send(answering, "next")
    assert [(cli.level, cli.prompts) for cli in answering.claudes.started] == [
        ("high", ["go", "b"]),
        ("low", ["next"]),
    ]
    assert f"notice: {RESTARTING}" in story(answering)


async def test_a_message_into_a_held_turn_starts_none_either(held: Bench) -> None:
    held.claudes.answers = knows_no_such_request
    await held.set_effort("low")

    await held.runner.send("b", block_id="r2")

    assert [(cli.level, cli.prompts) for cli in held.claudes.started] == [("high", ["go", "b"])]


# ------------------------------------------------------------- a message nobody takes


async def test_a_message_left_by_a_claude_that_ended_is_shown_as_unread(answering: Bench) -> None:
    await send(answering, "b", attachments=[SHOT])
    await send(answering, "c")

    answering.cli.ends(RuntimeError("exit code 137"))
    await until(lambda: not answering.runner.busy)

    assert story(answering)[2:] == [
        f"error: {ENDED}",
        "user: b",
        f"notice: {UNREAD}",
        "user: c",
        f"notice: {UNREAD}",
    ]
    assert stored_files() == []
    await send(answering, "on")
    assert answering.cli.prompts == ["on"], "it is not sent again"
    assert f"notice: {AGAIN}" in story(answering)


@pytest.mark.parametrize("end", ["it is killed", "the device ends", "it heeds no Stop"])
async def test_a_message_that_claude_was_at_is_not_called_unread(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, end: str
) -> None:
    """It names it with the first of its answer. Its own record has it, and its files, before."""
    monkeypatch.setattr(adapter, "DRAIN_TIMEOUT", 0.01)
    await send(bench, "b", attachments=[SHOT])
    bench.cli.begins()
    await bench.cli.heard()
    match end:
        case "it is killed":
            bench.cli.ends(RuntimeError("exit code 137"))
            await until(lambda: not bench.runner.busy)
        case "the device ends":
            await bench.runner.close()
        case _:
            assert await bench.runner.interrupt()

    lines = story(bench)
    assert lines[:2] == ["user: b", "started by: remote"]
    told = [line for line in lines if line.endswith("your message")]
    assert told == [f"notice: {UNANSWERED}"]
    assert len(stored_files()) == 1


async def test_nor_is_one_that_claude_does_not_drop(answering: Bench) -> None:
    """It has begun with it, or a hook of the person's looks at it, and no row says so yet."""
    cli = answering.cli
    await send(answering, "b", attachments=[SHOT])
    cli.finishes()
    await cli.heard()
    cli.looks_at(cli.prompts[-1])

    await answering.runner.close()

    assert story(answering)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        f"notice: {UNANSWERED}",
    ]
    assert len(stored_files()) == 1


@pytest.mark.parametrize("message", ["opens a turn", "goes into a held one", "is steered"])
async def test_a_message_that_claude_ends_on_is_told_of_once(
    bench: Bench, team: Team, monkeypatch: pytest.MonkeyPatch, message: str
) -> None:
    """The end is told while the message is still being written."""
    if message != "opens a turn":
        await send(bench, "go")
        bench.cli.takes("go")
    if message == "goes into a held one":
        bench.cli.finishes()
    await bench.cli.heard()
    before = len(story(bench))
    writing = held_up(monkeypatch, bench.cli, "query")
    sending = asyncio.create_task(send(bench, "b", attachments=[SHOT]))
    await writing.reached.wait()
    bench.cli.broken = True
    bench.cli.ends(RuntimeError("exit code 137"))
    await until(lambda: f"notice: {UNREAD}" in story(bench))
    writing.opened.set()

    accepted = "steered" if message == "is steered" else "sent"
    assert await sending == accepted, "the conversation says what became of it"
    assert bench.entry.queue == []
    lines = story(bench)[before:]
    assert lines.count("user: b") == 1
    assert [line for line in lines if line.startswith("notice")] == [f"notice: {UNREAD}"]
    await until(lambda: not stored_files())


async def test_it_is_told_of_though_the_next_message_follows_at_once(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """That one starts Claude again, and cuts off what goes on about the end of the last."""
    writing = held_up(monkeypatch, bench.cli, "query")
    dropping = held_up(monkeypatch, adapter, "drop")
    sending = asyncio.create_task(send(bench, "b", attachments=[SHOT]))
    await writing.reached.wait()
    bench.cli.broken = True
    bench.cli.ends(RuntimeError("exit code 137"))
    await dropping.reached.wait()
    writing.opened.set()
    await sending

    assert await send(bench, "c") == "sent"

    assert len(bench.claudes.started) == 2
    assert story(bench).count(f"notice: {UNREAD}") == 1


async def test_a_turn_that_ends_as_claude_does_ends_first(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    ending = held_up(monkeypatch, held.entry.channel, "end_turn")
    team.working = False
    await ending.reached.wait()
    held.cli.ends(RuntimeError("exit code 137"))
    await asyncio.sleep(0.01)
    ending.opened.set()

    await until(lambda: held.entry.session.state == "error")
    assert story(held)[2:] == ["ended: completed", f"error: {ENDED}"]


async def test_a_claude_that_quits_as_a_turn_ends_leaves_no_message_behind(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    ending = held_up(monkeypatch, held.entry.channel, "end_turn")
    team.working = False
    await ending.reached.wait()
    assert await send(held, "b") == "steered"
    held.cli.ends()
    await until(lambda: held.runner._down)
    ending.opened.set()

    await until(lambda: f"notice: {UNREAD}" in story(held))
    assert story(held)[2:] == [
        "ended: completed",
        f"error: {ENDED}",
        "user: b",
        f"notice: {UNREAD}",
    ]
    assert not held.runner.busy


async def test_a_message_left_by_a_claude_that_did_not_stop_is_shown_as_unread(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter, "DRAIN_TIMEOUT", 0.01)
    await send(answering, "b")

    assert await answering.runner.interrupt()

    assert story(answering)[2:] == [
        f"notice: {GIVING_UP}",
        "user: b",
        f"notice: {UNREAD}",
        "ended: interrupted",
    ]
    assert answering.claudes.prompts == [["go", "b"], []]
    assert not answering.runner.busy


async def test_a_message_left_by_a_close_is_shown_as_unread(answering: Bench) -> None:
    await send(answering, "b")
    closing = asyncio.create_task(answering.hub.archive({"session_id": "s1", "archived": True}))
    await until(lambda: answering.cli.interrupts == 1)
    assert answering.cli.recalled == ["b"], "or Claude goes on with it once it is stopped"
    answering.cli.finishes(subtype="error_during_execution", is_error=True)
    async with asyncio.timeout(1):
        await closing

    assert story(answering)[2:] == ["user: b", f"notice: {UNREAD}", "ended: interrupted"]
    session = answering.entry.session
    assert (session.archived, session.state, session.turn) == (True, "stopped", None)


@pytest.mark.parametrize("moment", ["end_turn", "begin_turn"])
async def test_a_close_between_two_turns_stops_what_claude_goes_on_with(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch, moment: str
) -> None:
    """The turn ends off the pump, with a message that Claude has at once."""
    cli, channel = held.cli, held.entry.channel
    ending = held_up(monkeypatch, channel, "end_turn")
    opening = held_up(monkeypatch, channel, "begin_turn")
    team.working = False
    await ending.reached.wait()
    assert await send(held, "b") == "steered"
    if moment == "begin_turn":
        ending.opened.set()
        await opening.reached.wait()
    closing = asyncio.create_task(held.hub.archive({"session_id": "s1", "archived": True}))
    await until(lambda: cli.interrupts == 1)
    assert cli.recalled == ["b"]
    ending.opened.set()
    opening.opened.set()
    async with asyncio.timeout(1):
        await closing

    lines = story(held)[2:]
    assert [line for line in lines if line.startswith("user")] == ["user: b"]
    assert lines.count(f"notice: {UNREAD}") == 1
    turns = [line for line in lines if line.startswith(("started", "ended"))]
    if moment == "end_turn":
        assert turns == ["ended: completed"], "and no other is opened"
    else:
        assert turns == ["ended: completed", "started by: remote", "ended: interrupted"]
    session = held.entry.session
    assert (session.archived, session.state, session.turn) == (True, "stopped", None)


@pytest.mark.parametrize("opens", [True, False], ids=["opening", "held"])
async def test_a_close_right_behind_a_message_waits_for_nothing(
    bench: Bench, team: Team, opens: bool
) -> None:
    """Claude drops it, and then there is nothing left that would have a result."""
    if not opens:
        await send(bench, "go")
        bench.cli.takes("go")
        bench.cli.finishes()
        await bench.cli.heard()
    assert await send(bench, "b") == "sent"
    async with asyncio.timeout(1):
        await bench.hub.archive({"session_id": "s1", "archived": True})

    assert (bench.cli.recalled, bench.cli.interrupts) == (["b"], 1)
    lines = story(bench)[0 if opens else 2 :]
    begun = ["started by: remote"] if opens else []
    assert lines == ["user: b", *begun, f"notice: {UNREAD}", "ended: interrupted"]


async def test_a_close_does_not_overtake_a_message(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude cannot drop what it does not have, and would go on with it."""
    cli = answering.cli
    writing = held_up(monkeypatch, cli, "query")
    sending = asyncio.create_task(answering.runner.steer("b", "id of b"))
    await writing.reached.wait()
    closing = asyncio.create_task(answering.hub.archive({"session_id": "s1", "archived": True}))
    await asyncio.sleep(0.01)
    assert cli.interrupts == 0
    writing.opened.set()

    assert await sending
    await until(lambda: cli.interrupts == 1)
    assert cli.recalled == ["b"]
    cli.finishes(subtype="error_during_execution", is_error=True)
    async with asyncio.timeout(1):
        await closing
    assert story(answering)[2:] == ["user: b", f"notice: {UNREAD}", "ended: interrupted"]


async def test_a_close_waits_for_what_a_hook_looks_at(bench: Bench) -> None:
    await send(bench, "b")
    bench.cli.looks_at("b")
    closing = asyncio.create_task(bench.hub.archive({"session_id": "s1", "archived": True}))
    await until(lambda: bench.cli.interrupts == 1)
    await asyncio.sleep(0.01)
    assert bench.runner.busy

    bench.cli.begins()
    bench.cli.finishes(subtype="error_during_execution", is_error=True, num_turns=0)
    async with asyncio.timeout(1):
        await closing
    assert story(bench) == ["user: b", "started by: remote", "ended: interrupted"]


@pytest.mark.parametrize("moment", ["before", "during"])
async def test_a_close_believes_claude_that_it_is_idle(bench: Bench, moment: str) -> None:
    """It can drop a prompt that it was about to begin with, and deny that. So it may be at it."""
    cli = bench.cli
    await send(bench, "b")
    cli.is_now("running")
    cli.looks_at("b")
    if moment == "before":
        cli.is_now("idle")
        await cli.heard()
    closing = asyncio.create_task(bench.hub.archive({"session_id": "s1", "archived": True}))
    await until(lambda: cli.interrupts == 1)
    if moment == "during":
        cli.is_now("idle")
    async with asyncio.timeout(1):
        await closing

    assert cli.recalled == []
    assert story(bench) == [
        "user: b",
        "started by: remote",
        "ended: interrupted",
        f"notice: {UNANSWERED}",
    ]


async def test_its_word_from_before_says_nothing_of_what_a_close_asks_it_to_drop(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It was idle until the message came, and is about to begin with that."""
    cli = answering.cli
    await send(answering, "b", attachments=[SHOT])
    cli.looks_at(cli.prompts[-1])
    asking = held_up(monkeypatch, cli._query, "_send_control_request")
    closing = asyncio.create_task(answering.hub.archive({"session_id": "s1", "archived": True}))
    await asking.reached.wait()
    cli.is_now("idle")
    await cli.heard()
    asking.opened.set()

    await closing
    assert story(answering)[2:] == ["ended: interrupted", "user: b", f"notice: {UNANSWERED}"]
    assert len(stored_files()) == 1


async def test_a_close_waits_for_nothing_where_claude_has_left_the_turn(answering: Bench) -> None:
    answering.cli.is_now("idle")
    await answering.cli.heard()

    async with asyncio.timeout(1):
        await answering.hub.archive({"session_id": "s1", "archived": True})

    assert story(answering)[2:] == ["ended: interrupted"]


@pytest.mark.parametrize("answers", [True, False])
async def test_claude_can_go_on_with_a_message_as_the_session_is_closed(
    answering: Bench, monkeypatch: pytest.MonkeyPatch, answers: bool
) -> None:
    """What became of it is told once Claude is let go of, for it may still answer until then."""
    cli = answering.cli
    await send(answering, "b", attachments=[SHOT])
    asking = held_up(monkeypatch, cli._query, "_send_control_request")
    closing = asyncio.create_task(answering.hub.archive({"session_id": "s1", "archived": True}))
    await asking.reached.wait()
    cli.finishes()
    cli.begins()
    if answers:
        cli.takes(cli.prompts[-1])
        cli.says("the answer")
    await cli.heard()
    asking.opened.set()

    await closing
    became = "claude: the answer" if answers else f"notice: {UNANSWERED}"
    assert story(answering)[2:] == ["ended: interrupted", "user: b", became]
    assert len(stored_files()) == 1


@pytest.mark.parametrize("deleted", [True, False])
async def test_a_message_that_crosses_the_end_of_its_session_does_not_reach_claude(
    bench: Bench, team: Team, monkeypatch: pytest.MonkeyPatch, deleted: bool
) -> None:
    """All that went on is seen to by then, and Claude would be gone before it had answered."""
    hub, this = bench.hub, {"session_id": "s1"}
    if not deleted:
        # A close stops the turn that the subagents hold open, and lets go of Claude after that.
        await send(bench, "go")
        bench.cli.takes("go")
        bench.cli.finishes()
        await bench.cli.heard()
    prompts, before = list(bench.cli.prompts), len(story(bench))
    getting_ready = held_up(monkeypatch, bench.runner, "_make_ready")
    sending = asyncio.create_task(send(bench, "b", attachments=[SHOT]))
    await getting_ready.reached.wait()
    owner, step = (bench.cli, "disconnect") if deleted else (bench.runner, "interrupt")
    under_way = held_up(monkeypatch, owner, step)
    ending = hub.delete(this) if deleted else hub.archive({**this, "archived": True})
    end = asyncio.create_task(ending)
    await until(under_way.reached.is_set)
    getting_ready.opened.set()

    with pytest.raises(RcError, match=CLOSED):
        await sending
    told = ["user: b", ": ".join(lost(CLOSED, "conflict"))]
    assert story(bench)[before:] == told
    assert bench.cli.prompts == prompts
    assert stored_files() == []
    under_way.opened.set()
    await end


@pytest.mark.parametrize("answers", [newest, knows_no_such_request])
async def test_an_end_without_a_stop_takes_back_what_waits(
    answering: Bench, answers: Answers
) -> None:
    """The device ends, or the session is deleted: Claude has a while to finish its turn then.

    One that does not say that it has dropped a message may be at it.
    """
    cli = answering.cli
    await send(answering, "b")
    answering.claudes.answers = answers

    await answering.runner.close()

    assert cli.recalled == (["b"] if answers is newest else [])
    assert not cli.runs
    told = UNREAD if answers is newest else UNANSWERED
    assert story(answering)[2:] == ["user: b", f"notice: {told}"]


async def test_a_message_that_an_idle_claude_never_takes_does_not_hold_the_session(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter, "UNTAKEN_S", 0.01)
    await send(answering, "b")
    answering.cli.finishes()
    answering.cli.is_now("idle")

    await until(lambda: not answering.runner.busy)

    assert answering.cli.recalled == [], "it could drop it later, and nobody would hear of that"
    assert story(answering)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        f"notice: {UNREAD}",
        "ended: error",
    ]


@pytest.mark.parametrize(("given", "stood_still"), [(1.0, 220.0), (60.0, 59.99)])
async def test_a_standstill_of_the_computer_is_no_time_that_claude_had(
    answering: Bench, monkeypatch: pytest.MonkeyPatch, given: float, stood_still: float
) -> None:
    """The time is up as it goes on, and what Claude has said by then is still to be read."""
    cli, loop = answering.cli, asyncio.get_running_loop()
    monkeypatch.setattr(adapter, "UNTAKEN_S", given)
    await send(answering, "b")
    cli.finishes()
    cli.is_now("idle")
    await cli.heard()
    await asyncio.sleep(0)
    clock = loop.time
    monkeypatch.setattr(loop, "time", lambda: clock() + stood_still)
    await asyncio.sleep(0.05)
    cli.is_now("running")
    cli.begins()
    cli.takes("b")
    cli.finishes()
    await cli.heard()

    assert story(answering)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        "ended: completed",
    ]


async def test_a_message_as_such_a_turn_ends_is_the_next_one(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter, "UNENDED_S", 0.01)
    ending = held_up(monkeypatch, answering.entry.channel, "end_turn")
    answering.cli.is_now("idle")
    await ending.reached.wait()
    assert await send(answering, "b") == "steered"
    ending.opened.set()
    answering.cli.is_now("running")
    answering.cli.begins()
    answering.cli.takes("b")
    answering.cli.finishes()
    await answering.cli.heard()

    assert story(answering)[2:] == [
        "ended: error",
        "started by: remote",
        "user: b",
        "ended: completed",
    ]


@pytest.mark.parametrize("moment", ["before", "during"])
async def test_only_what_waited_as_claude_said_so_counts_as_left_over(
    answering: Bench, monkeypatch: pytest.MonkeyPatch, moment: str
) -> None:
    """Another comes before that is settled, or while it is."""
    cli = answering.cli
    monkeypatch.setattr(adapter, "UNTAKEN_S", 0.02)
    telling = held_up(monkeypatch, answering.entry.channel, "notice")
    await send(answering, "b")
    cli.finishes()
    cli.is_now("idle")
    await cli.heard()
    await asyncio.sleep(0)
    monkeypatch.setattr(adapter, "UNTAKEN_S", 60.0)
    if moment == "during":
        await telling.reached.wait()
    assert await send(answering, "c") == "steered"
    telling.opened.set()
    await until(lambda: f"notice: {UNREAD}" in story(answering))
    await asyncio.sleep(0.01)
    assert answering.runner.busy, "Claude has its own while for that one"

    cli.is_now("running")
    cli.begins()
    cli.takes("c")
    cli.finishes()
    await cli.heard()
    assert story(answering)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        f"notice: {UNREAD}",
        "user: c",
        "ended: completed",
    ]


async def test_what_came_later_is_settled_in_its_turn(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter, "UNTAKEN_S", 0.02)
    await send(answering, "b")
    answering.cli.finishes()
    answering.cli.is_now("idle")
    await answering.cli.heard()
    await asyncio.sleep(0)
    await send(answering, "c")

    await until(lambda: not answering.runner.busy)

    assert story(answering)[4:] == [
        "user: b",
        f"notice: {UNREAD}",
        "user: c",
        f"notice: {UNREAD}",
        "ended: error",
    ]


async def test_a_turn_that_claude_is_at_again_is_not_taken_for_left(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It goes on while a message that it never took is being settled."""
    cli = answering.cli
    monkeypatch.setattr(adapter, "UNTAKEN_S", 0.01)
    telling = held_up(monkeypatch, answering.entry.channel, "notice")
    await send(answering, "b")
    cli.finishes()
    cli.is_now("idle")
    await telling.reached.wait()
    cli.is_now("running")
    await cli.heard()
    telling.opened.set()
    await asyncio.sleep(0.01)
    assert answering.runner.busy

    cli.begins()
    cli.says("one more thing")
    cli.finishes()
    await cli.heard()
    assert story(answering)[4:] == [
        "user: b",
        f"notice: {UNREAD}",
        "claude: one more thing",
        "ended: completed",
    ]


async def test_what_is_left_over_ends_once(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude says that it is idle again while the first time is still being dealt with."""
    monkeypatch.setattr(adapter, "UNTAKEN_S", 0.01)
    monkeypatch.setattr(adapter, "UNENDED_S", 0.01)
    telling = held_up(monkeypatch, answering.entry.channel, "notice")
    await send(answering, "b")
    answering.cli.finishes()
    answering.cli.is_now("idle")
    await telling.reached.wait()
    ending = held_up(monkeypatch, answering.entry.channel, "end_turn")
    answering.cli.is_now("idle")
    await ending.reached.wait()
    telling.opened.set()
    await asyncio.sleep(0.01)
    ending.opened.set()
    await until(lambda: not answering.runner.busy)
    await asyncio.sleep(0.01)

    assert story(answering)[4:] == ["user: b", f"notice: {UNREAD}", "ended: error"]


async def test_nor_is_a_message_that_a_claude_at_work_again_was_sent(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It waits for the tool that Claude runs by then, for as long as that takes."""
    cli = answering.cli
    monkeypatch.setattr(adapter, "UNTAKEN_S", 0.01)
    telling = held_up(monkeypatch, answering.entry.channel, "notice")
    await send(answering, "b")
    cli.finishes()
    cli.is_now("idle")
    await telling.reached.wait()
    cli.is_now("running")
    cli.begins()
    await cli.heard()
    assert await send(answering, "c") == "steered"
    telling.opened.set()
    await asyncio.sleep(0.05)
    assert "user: c" not in story(answering)

    cli.takes("c")
    cli.finishes()
    await cli.heard()
    assert story(answering)[4:] == [
        "user: b",
        f"notice: {UNREAD}",
        "user: c",
        "ended: completed",
    ]


async def test_nor_does_one_that_was_sent_into_a_held_turn(
    held: Bench, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = told_idle(held, monkeypatch)
    monkeypatch.setattr(adapter, "UNTAKEN_S", 0.01)
    await held.runner.send("b", block_id="r2")

    held.cli.is_now("idle")
    await until(lambda: bool(told))

    assert story(held)[2:] == ["user: b", f"notice: {UNREAD}"]
    assert held.runner.busy and held.runner.agent_idle


async def test_a_held_turn_is_nothing_that_claude_has_left_over(
    held: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is idle there for as long as its subagents work, and says so after each answer."""
    told = told_idle(held, monkeypatch)
    monkeypatch.setattr(adapter, "UNENDED_S", 0.01)
    held.cli.is_now("idle")
    await held.cli.heard()
    await asyncio.sleep(0.05)

    assert held.runner.busy
    assert told == [], "nothing has changed for the queue"


async def test_a_message_may_cross_claudes_word_that_it_is_idle(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter, "UNTAKEN_S", 0.02)
    await send(answering, "b")
    answering.cli.finishes()
    answering.cli.is_now("idle")
    await answering.cli.heard()
    answering.cli.is_now("running")
    await answering.cli.heard()
    await asyncio.sleep(0.05)
    assert answering.runner.busy

    answering.cli.begins()
    answering.cli.takes("b")
    answering.cli.finishes()
    await answering.cli.heard()
    assert story(answering)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        "ended: completed",
    ]


async def test_a_turn_that_claude_leaves_without_a_result_ends(
    answering: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Stop between two turns of the CLI's is followed by its word that it is idle alone."""
    monkeypatch.setattr(adapter, "UNENDED_S", 0.01)
    stopping = asyncio.create_task(answering.runner.interrupt())
    await until(lambda: answering.cli.interrupts == 1)
    answering.cli.is_now("idle")

    async with asyncio.timeout(1):
        assert await stopping
    assert story(answering)[2:] == ["ended: interrupted"]
    assert len(answering.claudes.started) == 1


@pytest.mark.parametrize("cut", ["broken", "cancelled"])
async def test_a_message_that_does_not_get_into_a_held_turn_leaves_the_turn_as_it_was(
    held: Bench, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    async def never(prompt: Any) -> None:
        await asyncio.Event().wait()

    if cut == "broken":
        held.cli.broken = True
        with pytest.raises(RcError, match="claude query failed"):
            await held.runner.send("b", [SHOT], block_id="r2")
    else:
        monkeypatch.setattr(held.cli, "query", never)
        sending = asyncio.create_task(held.runner.send("b", [SHOT], block_id="r2"))
        await until(lambda: "user: b" in story(held))
        await asyncio.sleep(0)
        sending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await sending

    assert story(held)[2] == "user: b"
    assert len(story(held)) == 4, "and a line that says it was not delivered"
    assert held.runner.busy and held.runner.agent_idle
    assert stored_files() == []


# ------------------------------------------------------------- a hook that refuses, a command


async def test_a_message_that_a_hook_refuses_ends_its_turn(bench: Bench) -> None:
    await send(bench, "my password")
    bench.cli.begins()
    bench.cli.refuses("my password", "no secrets here")
    bench.cli.finishes(num_turns=0)
    await bench.cli.heard()

    assert story(bench) == [
        "user: my password",
        "started by: remote",
        "notice: UserPromptSubmit operation blocked by hook:\nno secrets here",
        "ended: completed",
    ]


async def test_a_message_that_a_hook_refuses_during_a_turn_is_shown_there(
    answering: Bench,
) -> None:
    await send(answering, "b", attachments=[SHOT])
    [_, prompt] = answering.cli.prompts

    answering.cli.refuses(prompt, "no files here")
    answering.cli.says("the answer")
    answering.cli.finishes()
    await answering.cli.heard()

    assert story(answering)[2:] == [
        "user: b",
        "notice: UserPromptSubmit operation blocked by hook:\nno files here",
        "claude: the answer",
        "ended: completed",
    ]
    assert stored_files() == []


async def test_messages_that_a_hook_refuses_together_end_the_turn_they_opened(
    answering: Bench,
) -> None:
    cli = answering.cli
    await send(answering, "b")
    await send(answering, "c")
    cli.finishes()
    cli.takes("b")
    cli.begins()
    cli.refuses("b\nc", "no")
    cli.finishes(num_turns=0)
    await cli.heard()

    assert story(answering)[2:] == [
        "ended: completed",
        "started by: remote",
        "user: b",
        "user: c",
        "notice: UserPromptSubmit operation blocked by hook:\nno",
        "ended: completed",
    ]
    assert not answering.runner.busy


async def test_a_command_that_claude_answers_without_naming_it_ends_its_turn(bench: Bench) -> None:
    await send(bench, "/help")
    bench.cli.begins()
    bench.cli.says("/help isn't available in this environment.")
    bench.cli.finishes(num_turns=0)
    await bench.cli.heard()
    assert story(bench)[-1] == "ended: completed"
    assert not bench.runner.busy


async def test_nor_is_a_command_that_was_under_way_called_unread(bench: Bench) -> None:
    await send(bench, "/compact")
    bench.cli.begins()
    await bench.cli.heard()

    bench.cli.ends(RuntimeError("exit code 137"))
    await until(lambda: not bench.runner.busy)

    assert story(bench) == [
        "user: /compact",
        "started by: remote",
        f"error: {ENDED}",
        f"notice: {UNANSWERED}",
    ]
