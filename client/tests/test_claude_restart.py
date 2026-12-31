"""A Claude that has to be started again, and what becomes of the message, the Stop or the close.

On 2026-12-31 a restart for a new effort level took longer than a busy computer was given, and the
message it was made for was gone without a word.
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
from typing import Any

import pytest

from rc_client import attachments
from rc_client.agents.claude import adapter
from rc_client.errors import RcError
from rc_client.sessions import hub as hub_module
from tests.claude_helpers import (
    AGAIN,
    ENDED,
    GIVING_UP,
    RESTARTING,
    Bench,
    knows_no_such_request,
    lost,
    too_slow,
    until,
)
from tests.claude_helpers import bench as bench
from tests.helpers import drained

SHOT = {"name": "shot.png", "mime": "image/png", "data_base64": "aGVsbG8="}
MESSAGE = {"session_id": "s1", "id": "r1", "text": "go"}


@pytest.fixture
async def outdated(bench: Bench) -> Bench:
    """The next message needs a restart: a new level was chosen, and this CLI takes none."""
    bench.claudes.answers = knows_no_such_request
    await bench.set_effort("low")
    return bench


# ------------------------------------------------------------- a restart that fails


async def test_a_restart_that_is_too_slow_says_so_below_the_message(outdated: Bench) -> None:
    bench = outdated
    bench.claudes.failures = [too_slow()]

    with pytest.raises(RcError) as refused:
        await bench.runner.send("go", [SHOT], block_id="r1")

    assert (refused.value.code, refused.value.message) == ("agent_unavailable", adapter.TOO_SLOW)
    assert bench.conversation == [
        ("user_message", "go"),
        ("notice", RESTARTING),
        lost(adapter.TOO_SLOW),
    ]
    assert not bench.runner.busy
    folder = attachments.state_root() / "s1"
    assert not folder.is_dir() or not list(folder.rglob("*.png"))

    await bench.runner.send("go", block_id="r2")
    assert (bench.claudes.started[-1].level, bench.claudes.started[-1].prompts) == ("low", ["go"])
    assert bench.conversation[3:] == [
        ("user_message", "go"),
        ("notice", AGAIN),
        ("turn_started", ""),
    ]


async def test_a_restart_that_fails_otherwise_gives_its_reason(outdated: Bench) -> None:
    outdated.claudes.failures = [RuntimeError("no such session")]

    with pytest.raises(RcError, match="no such session") as refused:
        await outdated.runner.send("go", block_id="r1")

    assert refused.value.code == "agent_unavailable"
    assert outdated.conversation[-1] == lost("could not restart Claude Code: no such session")


async def test_a_queued_message_that_is_not_delivered_says_so_too(outdated: Bench) -> None:
    """Nobody waits for an answer when the queue sends, so the reason stands there as well."""
    bench = outdated
    bench.claudes.failures = [too_slow()]
    bench.entry.queue.append(
        {"id": "q1", "text": "later", "attachments": [], "source": "remote", "ts": 1}
    )

    async with bench.entry.lock:
        await bench.hub._drain_once(bench.entry)

    assert bench.conversation == [
        ("user_message", "later"),
        ("notice", RESTARTING),
        lost(adapter.TOO_SLOW),
        ("error", adapter.TOO_SLOW),
    ]
    assert not bench.runner.busy


# ------------------------------------------------------------- a Claude that is gone


@pytest.mark.parametrize("failure", [None, RuntimeError("exit code 137")])
async def test_a_claude_that_ended_is_started_again_by_the_next_message(
    bench: Bench, failure: Exception | None
) -> None:
    """A signal to quit ends it without a failure, and nobody has to know."""
    bench.claudes.started[0].ends(failure)
    await until(lambda: bench.runner._down)
    await asyncio.sleep(0)
    before = [("error", ENDED)] if failure is not None else []
    assert bench.conversation == before

    await bench.runner.send("go", block_id="r1")

    assert bench.claudes.prompts == [[], ["go"]]
    assert bench.conversation[len(before) :] == [
        ("user_message", "go"),
        ("notice", AGAIN),
        ("turn_started", ""),
    ]


async def test_a_claude_that_quits_in_the_middle_of_a_turn_leaves_the_session_usable(
    bench: Bench,
) -> None:
    await bench.runner.send("go", block_id="r1")
    await bench.entry.channel.emit_delta("assistant_text", "a1", "half of it")
    bench.claudes.started[0].ends()
    await until(lambda: not bench.runner.busy)
    said = [kind for kind, _ in bench.said("assistant_text", "error")]
    assert said == ["assistant_text", "error"]
    assert bench.said("error") == [("error", ENDED)]


async def test_a_message_that_finds_claude_gone_says_so_and_the_next_one_arrives(
    bench: Bench,
) -> None:
    """The device has not noticed yet that the CLI is gone."""
    bench.claudes.started[0].broken = True

    with pytest.raises(RcError) as refused:
        await bench.runner.send("go", block_id="r1")

    reason = "claude query failed: CLIConnectionError"
    assert (refused.value.code, refused.value.message) == ("agent_unavailable", reason)
    assert bench.conversation == [
        ("user_message", "go"),
        ("turn_started", ""),
        ("turn_completed", "error"),
        lost(reason),
    ]
    await bench.runner.send("again", block_id="r2")
    assert bench.claudes.prompts == [[], ["again"]]


async def test_a_command_starts_a_claude_that_did_not_come_up(bench: Bench) -> None:
    bench.claudes.failures = [too_slow()]
    with pytest.raises(RcError):
        await bench.restart()
    assert [command.name for command in await bench.runner.commands()] == ["compact"]

    await bench.runner.command("compact", None, "r1")

    assert bench.claudes.started[-1].prompts == ["/compact"]


# ------------------------------------------------------------- a turn that does not stop


@pytest.fixture
async def deaf(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> Bench:
    """A turn runs, and the CLI does not end it when it is asked to."""
    monkeypatch.setattr(adapter, "DRAIN_TIMEOUT", 0.01)
    await bench.hub.send(MESSAGE)
    return bench


async def test_a_stop_ends_the_turn_even_when_claude_does_not_come_back(deaf: Bench) -> None:
    deaf.claudes.failures = [too_slow()]

    with pytest.raises(RcError, match="did not start in time"):
        await deaf.runner.interrupt()

    assert not deaf.runner.busy
    assert deaf.said("turn_completed") == [("turn_completed", "interrupted")]


async def test_a_second_stop_waits_for_the_first(deaf: Bench) -> None:
    up = asyncio.Event()
    deaf.claudes.while_starting = up.wait
    stops = [asyncio.create_task(deaf.hub.stop({"session_id": "s1"})) for _ in range(2)]
    await until(lambda: len(deaf.claudes.started) == 2)
    stops.append(asyncio.create_task(deaf.hub.stop({"session_id": "s1"})))
    await asyncio.sleep(0.05)
    assert not any(stop.done() for stop in stops)

    up.set()
    await asyncio.gather(*stops)

    assert len(deaf.claudes.started) == 2, "one restart is enough"
    assert deaf.said("notice") == [("notice", GIVING_UP)]
    assert deaf.said("turn_completed") == [("turn_completed", "interrupted")]

    await deaf.hub.send({**MESSAGE, "id": "r2", "text": "on"})
    deaf.claudes.started[-1].finishes()
    await until(lambda: not deaf.runner.busy)
    assert deaf.claudes.prompts == [["go"], ["on"]]
    assert deaf.said("turn_completed")[1:] == [("turn_completed", "completed")]


async def test_a_turn_that_ends_at_the_last_moment_does_not_end_the_next_one(
    deaf: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its result comes as the Stop gives up on it, and a message was waiting for that."""
    await deaf.hub.send({**MESSAGE, "id": "r2", "text": "next", "mode": "queue"})
    notice = deaf.entry.channel.notice

    async def meanwhile(level: str, text: str) -> None:
        await notice(level, text)
        if text == GIVING_UP:
            deaf.claudes.started[0].finishes()
            await until(lambda: ("user_message", "next") in deaf.conversation)

    monkeypatch.setattr(deaf.entry.channel, "notice", meanwhile)

    await deaf.runner.interrupt()
    await drained(deaf.entry)

    assert deaf.claudes.prompts == [["go"], ["next"]]
    assert deaf.runner.busy, "the next turn goes on"
    assert deaf.said("turn_started", "turn_completed") == [
        ("turn_started", ""),
        ("turn_completed", "interrupted"),
        ("turn_started", ""),
    ]


async def test_a_turn_ends_even_when_that_cannot_be_written_down(
    deaf: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full disk. Every later Stop would wait for this turn, and the session with it."""

    async def full(*args: Any, **kwargs: Any) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as broken:
        broken.setattr(deaf.entry.channel, "notice", full)
        with pytest.raises(sqlite3.OperationalError):
            await deaf.runner.interrupt()
    assert not deaf.runner.busy

    await deaf.hub.send({**MESSAGE, "id": "r2"})
    monkeypatch.setattr(deaf.entry.channel, "error", full)
    deaf.claudes.started[-1].ends(RuntimeError("exit code 137"))
    await until(lambda: not deaf.runner.busy)


# ------------------------------------------------------------- a close meanwhile


@pytest.mark.parametrize("moment", ["while_ending", "while_starting"])
async def test_a_close_ends_a_restart_and_the_message_that_waits_for_it(
    outdated: Bench, moment: str
) -> None:
    bench = outdated
    reached, go_on = asyncio.Event(), asyncio.Event()

    async def slowly() -> None:
        reached.set()
        await go_on.wait()

    setattr(bench.claudes, moment, slowly)
    sending = asyncio.create_task(bench.hub.send(MESSAGE))
    await reached.wait()

    closing = asyncio.create_task(bench.hub.archive({"session_id": "s1", "archived": True}))
    if moment == "while_ending":
        await asyncio.sleep(0.01)
        go_on.set()
    async with asyncio.timeout(1):
        await closing
        with pytest.raises(RcError) as refused:
            await sending

    assert (refused.value.code, refused.value.message) == ("conflict", adapter.CLOSED)
    assert bench.conversation == [
        ("user_message", "go"),
        ("notice", RESTARTING),
        lost(adapter.CLOSED, "conflict"),
    ]
    assert not any(cli.runs or cli.prompts for cli in bench.claudes.started)
    session = bench.entry.session
    assert (session.archived, session.state, bench.entry.runner) == (True, "stopped", None)
    assert not bench.entry.lock.locked()


async def test_a_close_refuses_the_message_that_waits_for_the_turn_to_stop(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It would go to the Claude that is being ended, as sent, and nobody would answer it."""
    monkeypatch.setattr(hub_module, "CLOSE_TIMEOUT", 0.05)
    await bench.hub.send(MESSAGE)
    gone = asyncio.Event()
    bench.claudes.while_ending = gone.wait
    instead = {**MESSAGE, "id": "r2", "text": "instead", "mode": "interrupt"}
    sending = asyncio.create_task(bench.hub.send(instead))
    await until(lambda: bench.runner._interrupting)

    closing = asyncio.create_task(bench.hub.archive({"session_id": "s1", "archived": True}))
    async with asyncio.timeout(1):
        with pytest.raises(RcError, match="the session was closed") as refused:
            await sending
    assert refused.value.code == "conflict"
    with pytest.raises(RcError, match=adapter.CLOSED):
        await bench.runner.send("go", block_id="r3")

    gone.set()
    await closing
    assert bench.claudes.prompts == [["go"]]
    assert bench.said("user_message") == [("user_message", "go")]


async def test_a_close_ends_a_stop_that_waits_for_the_turn(bench: Bench) -> None:
    await bench.hub.send(MESSAGE)
    stopping = asyncio.create_task(bench.runner.interrupt())
    await asyncio.sleep(0)

    await bench.runner.close()

    async with asyncio.timeout(1):
        assert await stopping
    assert len(bench.claudes.started) == 1, "nothing is started for a session that is closed"
    assert bench.said("notice") == []


async def test_a_close_ends_a_stop_that_starts_claude_again(
    deaf: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The session stays closed: the turn it was in ended with it, and nothing is said of it."""
    monkeypatch.setattr(hub_module, "CLOSE_TIMEOUT", 0.05)
    deaf.claudes.while_starting = asyncio.Event().wait
    stopping = asyncio.create_task(deaf.hub.stop({"session_id": "s1"}))
    await until(lambda: len(deaf.claudes.started) == 2)

    async with asyncio.timeout(1):
        await deaf.hub.archive({"session_id": "s1", "archived": True})
        with pytest.raises(RcError, match=adapter.CLOSED):
            await stopping

    session = deaf.entry.session
    assert (session.archived, session.state, session.turn) == (True, "stopped", None)
    assert deaf.said("turn_completed") == []
    assert not any(cli.runs for cli in deaf.claudes.started)


# ------------------------------------------------------------- a request cut off meanwhile


@pytest.mark.parametrize("steps", range(4))
async def test_a_message_cut_off_during_a_restart_is_not_sent(
    outdated: Bench, monkeypatch: pytest.MonkeyPatch, steps: int
) -> None:
    """Its own end is not taken for that of the tasks the restart ends."""
    reached = asyncio.Event()
    let_go = outdated.runner._let_go

    async def noticed() -> None:
        reached.set()
        await let_go()

    monkeypatch.setattr(outdated.runner, "_let_go", noticed)
    sending = asyncio.create_task(outdated.runner.send("go", block_id="r1"))
    await reached.wait()
    for _ in range(steps):
        await asyncio.sleep(0)
    sending.cancel()

    with pytest.raises(asyncio.CancelledError):
        await sending
    assert not any(cli.prompts for cli in outdated.claudes.started)

    await outdated.runner.send("go", block_id="r2")
    assert outdated.claudes.started[-1].prompts == ["go"]


async def test_a_start_that_is_cut_off_is_not_taken_for_a_claude_that_runs(bench: Bench) -> None:
    bench.claudes.while_starting = asyncio.Event().wait
    restarting = asyncio.create_task(bench.restart())
    await until(lambda: bench.runner._opening is not None and len(bench.claudes.started) == 2)
    await asyncio.sleep(0)
    assert bench.runner._opening is not None
    bench.runner._opening.cancel()

    with pytest.raises(asyncio.CancelledError):
        await restarting
    assert bench.runner._down


# ------------------------------------------------------------- how long it may take


async def test_claude_has_two_minutes_to_start(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(adapter.START_TIMEOUT_ENV)
    await bench.restart()
    assert os.environ[adapter.START_TIMEOUT_ENV] == "120000"

    monkeypatch.setenv(adapter.START_TIMEOUT_ENV, "300000")
    await bench.restart()
    assert os.environ[adapter.START_TIMEOUT_ENV] == "300000", "the person's own limit stays"
