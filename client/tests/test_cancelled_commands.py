"""A command cancelled in the terminal does not hold back what waits for it (amendment A85).

Claude Code 2.1.358 writes no row for a `/compact` that Escape ends, and runs no hook. Its own
record of the process says within a third of a second that it is idle, as measured on the real one.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any

import pytest

from rc_client.agents.claude import live
from rc_client.models import now_ms
from rc_client.sessions import typist
from rc_client.sessions.ptys import TerminalState
from tests.limit_helpers import write_record
from tests.test_shared_commands import Attach, Attached, attach, clock
from tests.test_shared_steering import Later
from tests.test_typist_in_turn import BoxTerminal

__all__ = ["attach", "clock"]


async def at_work(attach: Attach, clock: Later, line: str = "/compact") -> Attached:
    """An app has sent this command to an idle Claude Code, which is at it."""
    cli: Attached = await attach()
    cli.hub.shared.clock = lambda: int(clock.time() * 1000)
    await cli.send(line)
    await cli.reads()
    return cli


def says(cli: Attached, status: str, since: float, **more: Any) -> None:
    """Claude Code's own record says so, since that many seconds from now."""
    changed = now_ms() + int(since * 1000)
    write_record(cli.terminal.pid, "sess-1", status=status, statusUpdatedAt=changed, **more)


async def looks(cli: Attached, clock: Later, at: float) -> None:
    """The reader's pass that many seconds from now. No row has come."""
    clock.ahead = at
    await cli.reads()


@pytest.mark.parametrize("status", ["idle", "shell"])
@pytest.mark.parametrize("line", ["/compact", "/tidy notes.md"])
async def test_a_message_goes_once_the_command_is_cancelled(
    attach: Attach, clock: Later, line: str, status: str
) -> None:
    cli = await at_work(attach, clock, line)
    assert (await cli.send("then the tests"))["accepted"] == "queued"
    says(cli, status, since=5.0)
    await looks(cli, clock, at=8.0)
    assert (cli.injected(), cli.waiting()) == (["then the tests"], [])


async def test_so_does_a_command(attach: Attach, clock: Later) -> None:
    cli = await at_work(attach, clock)
    await cli.send("/tidy")
    await cli.send("then the tests")
    says(cli, "idle", since=5.0)
    await looks(cli, clock, at=8.0)
    assert (cli.terminal.sent, cli.waiting()) == (["/compact", "/tidy"], ["then the tests"])


async def test_the_line_that_escape_leaves_in_the_prompt_box_is_nobody_s_to_send(
    attach: Attach, clock: Later
) -> None:
    """With any words there the next command is given up after a minute, and the queue goes on."""
    cli = await at_work(attach, clock)
    await cli.send("/tidy")
    await cli.send("then the tests")
    cli.terminal.box = "/compact "
    says(cli, "idle", since=5.0)
    await looks(cli, clock, at=8.0)
    assert (cli.terminal.box, cli.waiting()) == ("/compact ", ["/tidy", "then the tests"])
    await looks(cli, clock, at=70.0)
    assert (cli.terminal.sent, cli.injected()) == (["/compact"], ["then the tests"])
    assert ("error", typist.UNSENT) in cli.rows()


@pytest.mark.parametrize(
    "said",
    [
        None,
        {"status": "busy", "since": 0.1},
        {"status": "waiting", "since": 5.0, "waitingFor": "dialog open"},
        {"status": "idle", "since": -5.0},
        {"status": "idle", "since": 119.0},
        {"status": "idle", "since": 5.0, "sessionId": "another-session"},
    ],
    ids=["no record", "at it", "a dialog", "idle before", "idle for a moment", "another session"],
)
async def test_it_waits_while_nothing_says_that_the_command_is_over(
    attach: Attach, clock: Later, said: dict[str, Any] | None
) -> None:
    cli = await at_work(attach, clock)
    await cli.send("then the tests")
    if said is not None:
        says(cli, **said)
    await looks(cli, clock, at=120.0)
    assert (cli.injected(), cli.waiting()) == ([], ["then the tests"])


class Slow(BoxTerminal):
    """It takes its time over the letters of a command, before their Enter."""

    def __init__(self) -> None:
        super().__init__(in_turn=False)
        self.lettered, self.go_on = asyncio.Event(), asyncio.Event()

    async def keys(self, data: str, clear: bool = False) -> TerminalState:
        if data == "/compact":
            self.lettered.set()
            await self.go_on.wait()
        return await super().keys(data, clear)


async def test_an_idle_that_began_before_the_enter_is_not_the_command_s_end(
    attach: Attach,
) -> None:
    cli = await attach(Slow(), works=True)
    await cli.send("/compact")
    await cli.send("then the tests")
    turn_ends = asyncio.create_task(cli.reads())
    await cli.terminal.lettered.wait()
    says(cli, "idle", since=1.0)
    cli.hub.shared.clock = lambda: now_ms() + 4000
    await cli.hub.shared.tick(cli.entry, False)
    cli.terminal.go_on.set()
    await turn_ends
    await cli.reads()
    assert cli.terminal.sent == ["/compact"]
    assert (cli.injected(), cli.waiting()) == ([], ["then the tests"])


async def test_a_row_that_comes_all_the_same_is_the_command_s_own(
    attach: Attach, clock: Later
) -> None:
    cli = await at_work(attach, clock)
    await cli.send("then the tests")
    says(cli, "idle", since=5.0)
    await looks(cli, clock, at=8.0)
    assert await cli.row("/compact") is True
    assert cli.rows() == [("user_message", "/compact"), ("user_message", "then the tests")]


async def test_the_record_is_read_in_a_thread_and_only_while_something_waits_for_a_command_alone(
    attach: Attach, clock: Later, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_the_loop: list[bool] = []

    def idle_since(pid: int, session_id: str) -> None:
        on_the_loop.append(threading.current_thread() is threading.main_thread())

    monkeypatch.setattr(live, "idle_since", idle_since)
    cli = await at_work(attach, clock)
    await looks(cli, clock, at=5.0)
    assert on_the_loop == []
    await cli.send("/tidy")
    await looks(cli, clock, at=10.0)
    assert on_the_loop == [False]
    # Somebody's prompt holds it as well, then the turn that begins, and their words in the box.
    await cli.hook("prompt")
    await cli.reads()
    await cli.reads(running=True)
    cli.terminal.box = "their words"
    await looks(cli, clock, at=20.0)
    await looks(cli, clock, at=30.0)
    assert (on_the_loop, cli.waiting()) == ([False], ["/tidy"])
    assert "/tidy" in cli.typed()
