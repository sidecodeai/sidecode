"""A Codex thread whose attach was cut off, because the tick it ran in was given up.

Attaching is a resume and then the thread's history, each a round trip to the shared daemon. A tick
given up in between left the thread with a runner that was never subscribed, or with one that never
published what it had missed, and every later tick took the thread for attached.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from rc_client.agents.codex.daemon.session import CodexDaemonSession
from rc_client.models import Session
from tests.process_helpers import promptly, until
from tests.test_codex_daemon_sessions import THREAD, Harness, harness, thread_row

__all__ = ["harness"]

MISSED = "said while the device was away"


async def tick_waiting_for(harness: Harness, method: str) -> asyncio.Task[None]:
    """A tick that has found one loaded thread, and whose `method` the daemon never answers."""
    harness.daemon.replies |= {
        "thread/list": {"data": [thread_row()]},
        "thread/loaded/list": {"data": [THREAD]},
        "thread/read": {"thread": thread_row()},
        "thread/resume": {"thread": thread_row()},
        "thread/items/list": {"data": [{"id": "a1", "type": "agentMessage", "text": MISSED}]},
    }
    harness.daemon.silent.add(method)
    assert await harness.service.start("/bin/codex") is True
    tick = asyncio.create_task(harness.service.refresh())
    await until(lambda: bool(harness.daemon.sent(method)))
    return tick


async def give_up(tick: asyncio.Task[Any]) -> None:
    tick.cancel()
    with pytest.raises(asyncio.CancelledError):
        await promptly(tick)


def assert_attached(harness: Harness) -> None:
    """The thread is followed, and the apps have what was said in it before."""
    runner = harness.hub.entry(THREAD).runner
    assert isinstance(runner, CodexDaemonSession) and runner.subscribed
    assert [event["text"] for event in harness.events("assistant_text")] == [MISSED]


@pytest.mark.parametrize("listed", [True, False], ids=["listed", "no-listing"])
@pytest.mark.parametrize("unanswered", ["thread/resume", "thread/items/list"])
async def test_the_next_tick_takes_the_thread_again(
    harness: Harness, unanswered: str, listed: bool
) -> None:
    await give_up(await tick_waiting_for(harness, unanswered))
    harness.daemon.silent.clear()
    # What the mirror asks before it reads a rollout: it would publish this one a second time.
    assert harness.service.knows(THREAD) is True
    if not listed:
        harness.daemon.errors["thread/list"] = "the state database is busy"

    await promptly(harness.service.refresh())

    assert_attached(harness)


@pytest.mark.parametrize("state", ["readonly", "running"])
async def test_a_thread_the_mirror_had_as_the_terminals_is_taken_again(
    harness: Harness, state: Any
) -> None:
    """How the mirror left the session says nothing about whether the new runner is in use."""
    turn = {"turn_id": "t-mirror", "started_at": 1} if state == "running" else None
    harness.hub.register_mirrored(
        Session(
            session_id=THREAD,
            device_id="dev-1",
            agent="codex",
            cwd="/repo",
            state=state,
            turn=turn,
            origin="terminal",
            control="terminal",
        )
    )
    await give_up(await tick_waiting_for(harness, "thread/resume"))
    harness.daemon.silent.clear()

    await promptly(harness.service.refresh())

    assert_attached(harness)


async def test_a_runner_with_a_message_on_its_way_stays(harness: Harness) -> None:
    """Another one would not know the message for the device's own, and would show it twice."""
    tick = await tick_waiting_for(harness, "thread/resume")
    runner = harness.hub.entry(THREAD).runner
    message = {"id": "m-1", "session_id": THREAD, "text": "carry on"}
    sending = asyncio.create_task(harness.hub.send(message))
    await until(lambda: len(harness.daemon.sent("thread/resume")) == 2)

    await give_up(tick)

    assert runner is not None and harness.hub.entry(THREAD).runner is runner
    await give_up(sending)


async def test_a_runner_with_a_turn_stays_and_ends_it(harness: Harness) -> None:
    """Another one would not know of the turn, and the session would read as running for good."""
    tick = await tick_waiting_for(harness, "thread/items/list")
    entry = harness.hub.entry(THREAD)
    turn = {"threadId": THREAD, "turn": {"id": "turn-1", "status": "completed"}}
    await harness.daemon.notify("turn/started", turn)
    await until(lambda: entry.session.turn is not None)

    await give_up(tick)

    await harness.daemon.notify("turn/completed", turn)
    await until(lambda: entry.session.turn is None)
    assert entry.session.state == "idle"


async def test_a_runner_with_an_open_approval_stays_and_takes_the_answer(harness: Harness) -> None:
    """Another one would show it a second time, and this one would refuse it in the end."""
    tick = await tick_waiting_for(harness, "thread/items/list")
    approval = {"threadId": THREAD, "command": "ls", "availableDecisions": ["accept", "cancel"]}
    await harness.daemon.ask(7, "item/commandExecution/requestApproval", approval)
    await until(lambda: harness.hub.entry(THREAD).session.state == "needs_approval")

    await give_up(tick)

    shown = harness.events("approval")[-1]
    answer = {
        "session_id": THREAD,
        "request_id": shown["request_id"],
        "option_id": shown["options"][0]["id"],
    }
    await promptly(harness.hub.approve(answer))
    await until(lambda: harness.events("approval")[-1]["status"] == "resolved")
