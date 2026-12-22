"""What crosses a Close or a Take over of one session from the apps (A10, A61, A72).

A second Close, a Take over, a message, or a bridge that dials in. Each of them waits for the
session's lock, and goes by what it finds then: a session that is closed stays closed, and never
more than one Claude Code works in one.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from rc_client import procscan
from rc_client.agents import registry as agents
from rc_client.agents.claude import holders, transcripts
from rc_client.errors import RcError
from rc_client.procscan import Scan
from rc_client.sessions import hub as hub_module
from rc_client.sessions.attach import SessionStart
from rc_client.sessions.hub import SessionEntry
from tests.close_helpers import only_own_processes, signals_sent
from tests.test_close_dead_terminal import CLOSE, FILED, holder, row, state_of, terminals
from tests.test_close_terminal import Built, attached, claude, cli, standing_in, stop
from tests.test_hub import FakeRunner
from tests.test_session_start import TERMINAL_PID, FakeAttachment

__all__ = ["only_own_processes"]

TAKE_OVER = {"session_id": "s-1"}


class Step:
    """Something a request waits for, which is over when the test says so."""

    def __init__(self) -> None:
        self.asked = 0
        self.begun = asyncio.Event()
        self.over = asyncio.Event()

    async def __call__(self, *_: Any) -> bool:
        self.asked += 1
        self.begun.set()
        await self.over.wait()
        return True


@pytest.fixture
def ending(monkeypatch: pytest.MonkeyPatch) -> Step:
    """The end of the terminal's CLI that a Close waits for."""
    step = Step()
    monkeypatch.setattr(agents, "close_terminal_in_agent", step)
    return step


@pytest.fixture
def releasing(monkeypatch: pytest.MonkeyPatch) -> Step:
    """The end of it that a Take over waits for."""
    step = Step()
    monkeypatch.setattr(holders, "release_holder", step)
    return step


@pytest.fixture
async def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Built]:
    monkeypatch.setattr(transcripts, "find_transcript", lambda session_id: None)
    [info] = claude()
    made = Built(tmp_path, [replace(info, capabilities=[*info.capabilities, "takeover"])])
    yield made
    await made.hub.close()
    made.registry.close()


@pytest.fixture
def resumed(built: Built, monkeypatch: pytest.MonkeyPatch) -> list[FakeRunner]:
    """Every process the device has started to go on with a session."""
    runners: list[FakeRunner] = []

    async def build(entry: SessionEntry, *_: Any, **__: Any) -> FakeRunner:
        runners.append(FakeRunner(entry.channel))
        return runners[-1]

    monkeypatch.setattr(built.hub, "_build_runner", build)
    return runners


async def go_on() -> None:
    """Let every request go as far as it can without a step that is not over."""
    for _ in range(50):
        await asyncio.sleep(0)


# ------------------------------------------------------------- during a Close


@pytest.mark.parametrize("late", [False, True])
async def test_a_bridge_that_dials_in_during_a_close_does_not_bring_the_session_back(
    built: Built, ending: Step, late: bool
) -> None:
    """The device was updated, say, and every bridge dials back. `late` is one whose CLI is still
    being looked at when the close is over."""
    entry = row(built, holder=holder(TERMINAL_PID))
    looked = asyncio.Event()

    async def start_of(pid: int) -> str:
        await looked.wait()
        return "s"

    built.hub.process_start = start_of
    if not late:
        looked.set()
    closing = asyncio.create_task(built.hub.archive(CLOSE))
    await ending.begun.wait()
    bridge = FakeAttachment("s-1")
    dialling = asyncio.create_task(built.hub.attach_registered(bridge))
    await go_on()
    ending.over.set()
    await closing
    looked.set()
    await dialling
    assert (bridge.reachable, entry.shared) == (False, None)
    assert state_of(entry.session.to_dict()) == FILED

    # The bridge of a CLI that is there after all dials again, and is let in.
    again = FakeAttachment("s-1")
    await built.hub.attach_registered(again)
    assert again.reachable
    assert state_of(entry.session.to_dict()) == (False, "shared", "idle")


async def test_a_cli_that_goes_on_to_another_session_during_a_close_is_left_alone(
    built: Built, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`/resume` in the terminal, and a Close of the session it leaves. The CLI's hook is heard
    while the close looks at the process, and its bridge can only be moved afterwards."""
    process = await cli()
    try:
        look = Step()

        async def scan() -> Scan:
            await look()
            return Scan(procs=[standing_in(process, "claude")], complete=True)

        async def start_of(pid: int) -> str:
            return "s"

        built.hub.process_start = start_of
        await attached(built, process.pid)
        monkeypatch.setattr(procscan, "scan_processes", scan)
        sent = signals_sent(monkeypatch)
        closing = asyncio.create_task(built.hub.archive(CLOSE))
        await look.begun.wait()
        moved = SessionStart("s-2", "/repo", process.pid, "resume", "")
        moving = asyncio.create_task(built.hub.attach_session_started(moved))
        await go_on()
        look.over.set()
        assert state_of((await closing)["session"]) == FILED
        await moving
        assert sent == []
        assert str(built.hub.entry("s-2").session.control) == "shared"
    finally:
        await stop(process)


async def test_a_cli_that_ends_as_it_goes_on_to_another_session_is_not_left_in_that(
    built: Built, ending: Step, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The hook of a `/resume` is heard after the signal of the close, and the CLI has gone before
    its bridge can be moved. The other session was `shared` for good then, with nobody in it to
    take the messages it accepted."""

    async def start_of(pid: int) -> str:
        return "s"

    built.hub.process_start = start_of
    monkeypatch.setattr(hub_module, "EXIT_SETTLE", 0.0)
    terminals(monkeypatch)
    bridge = FakeAttachment("s-1")
    await built.hub.attach_registered(bridge)
    closing = asyncio.create_task(built.hub.archive(CLOSE))
    await ending.begun.wait()
    moved = SessionStart("s-2", "/repo", TERMINAL_PID, "resume", "")
    moving = asyncio.create_task(built.hub.attach_session_started(moved))
    await go_on()
    assert bridge.session_id == "s-2", "the move has begun, and waits for the close"
    # What the channel's server does when the connection of a bridge has ended.
    bridge.detach()
    await built.hub.attach_closed(bridge)
    ending.over.set()
    await asyncio.gather(closing, moving)
    assert "s-2" not in built.hub.entries or built.hub.entry("s-2").shared is None


async def test_a_second_close_finds_the_session_closed(built: Built, ending: Step) -> None:
    """Two apps, or two presses. Looking for the CLI again could only find somebody else's."""
    row(built, holder=holder(TERMINAL_PID))
    closes = [asyncio.create_task(built.hub.archive(CLOSE)) for _ in range(2)]
    await ending.begun.wait()
    ending.over.set()
    assert [state_of((await close)["session"]) for close in closes] == [FILED, FILED]
    assert ending.asked == 1


# --------------------------------------------------------- during a Take over


@pytest.mark.parametrize("first", ["take over", "close"])
async def test_a_take_over_and_a_close_at_once_leave_nothing_running(
    built: Built, ending: Step, releasing: Step, resumed: list[FakeRunner], first: str
) -> None:
    """Whichever was first, the person has closed the session, and nothing goes on in it."""
    entry = row(built, holder=holder(TERMINAL_PID))

    async def take_over() -> None:
        # After a close no terminal is left to take it from.
        with contextlib.suppress(RcError):
            await built.hub.takeover(TAKE_OVER)

    async def close() -> None:
        await built.hub.archive(CLOSE)

    requests = []
    for request in (take_over, close) if first == "take over" else (close, take_over):
        requests.append(asyncio.create_task(request()))
        await go_on()
    ending.over.set()
    await go_on()
    releasing.over.set()
    await asyncio.gather(*requests)
    assert (entry.runner, state_of(entry.session.to_dict())) == (None, FILED)
    assert [runner.shut_down for runner in resumed] == [True] * len(resumed)


@pytest.mark.parametrize("started_by", ["a take over", "a message"])
async def test_a_close_while_the_device_starts_its_own_process_ends_that(
    built: Built,
    releasing: Step,
    resumed: list[FakeRunner],
    monkeypatch: pytest.MonkeyPatch,
    started_by: str,
) -> None:
    """Nobody holds the session for the seconds it takes: no terminal any more, and not the device
    yet. The close was over at once, and the process went on in a session that was closed."""
    starting = Step()
    monkeypatch.setattr(FakeRunner, "start", starting)
    terminals(monkeypatch)
    releasing.over.set()
    entry = row(built, holder=holder(TERMINAL_PID))
    if started_by == "a take over":
        going = asyncio.create_task(built.hub.takeover(TAKE_OVER))
    else:
        entry.session.control, entry.session.state = "none", "idle"
        message = {"session_id": "s-1", "id": "m-1", "text": "go on"}
        going = asyncio.create_task(built.hub.send(message))
    await starting.begun.wait()
    closing = asyncio.create_task(built.hub.archive(CLOSE))
    await go_on()
    starting.over.set()
    await asyncio.gather(going, closing)
    assert (entry.runner, state_of(entry.session.to_dict())) == (None, FILED)
    assert [runner.shut_down for runner in resumed] == [True]


async def test_a_bridge_that_dials_in_during_a_take_over_is_let_go(
    built: Built, releasing: Step, resumed: list[FakeRunner]
) -> None:
    """Its CLI is on its way out, and the session is the device's when the lock is free."""
    entry = row(built, holder=holder(TERMINAL_PID))
    taking = asyncio.create_task(built.hub.takeover(TAKE_OVER))
    await releasing.begun.wait()
    bridge = FakeAttachment("s-1", pid=0)
    dialling = asyncio.create_task(built.hub.attach_registered(bridge))
    await go_on()
    releasing.over.set()
    await asyncio.gather(taking, dialling)
    assert (bridge.reachable, entry.shared, entry.runner) == (False, None, resumed[0])
    assert state_of(entry.session.to_dict()) == (False, "remote", "idle")


async def test_a_message_sent_during_a_take_over_goes_to_the_process_it_starts(
    built: Built, releasing: Step, resumed: list[FakeRunner]
) -> None:
    row(built, holder=holder(TERMINAL_PID))
    taking = asyncio.create_task(built.hub.takeover(TAKE_OVER))
    await releasing.begun.wait()
    message = {"session_id": "s-1", "id": "m-1", "text": "go on"}
    sending = asyncio.create_task(built.hub.send(message))
    await go_on()
    releasing.over.set()
    await taking
    assert await sending == {"accepted": "sent"}
    assert [runner.sent for runner in resumed] == [["go on"]]
