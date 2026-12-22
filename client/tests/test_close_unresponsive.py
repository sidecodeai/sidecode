"""Amendment A72: Close ends a CLI that does not react.

A CLI can be wedged for good on a terminal nobody reads any more, and handles no SIGTERM then, so
every Close of its session was a `conflict`. It is killed now, still within the close's ten seconds,
and only by Close: the very process that was asked to go, looked at again as before any signal.
"""

from __future__ import annotations

import asyncio
import signal
from collections.abc import AsyncIterator
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from rc_client import procscan
from rc_client.agents import registry as agents
from rc_client.agents.claude import holders, transcripts
from rc_client.agents.registry import CloseSpec
from rc_client.errors import RcError
from rc_client.procscan import Proc, Scan
from rc_client.sessions import ending
from rc_client.sessions import hub as hub_module
from rc_client.sessions.channel import SessionChannel
from rc_client.sessions.hub import SessionEntry
from rc_client.sessions.ptys import TerminalState
from tests.close_helpers import (
    UNREADABLE,
    deaf_cli,
    machine,
    only_own_processes,
    signals_sent,
)
from tests.test_close_terminal import (
    Built,
    Terminal,
    attached,
    claude,
    cli,
    closes_terminals,
    standing_in,
    stop,
)
from tests.test_grok_runner import wait_for
from tests.test_hub import FakeRunner
from tests.test_pi_extension import Bench, bench, connect, settle

__all__ = ["bench", "only_own_processes"]

Attached = tuple[Built, asyncio.subprocess.Process]
CLOSE = {"session_id": "s-1", "archived": True}


@pytest.fixture(autouse=True)
def soon_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """A CLI is given up on at once, with all the time a close has still to come after that."""
    monkeypatch.setattr(transcripts, "find_transcript", lambda session_id: None)
    monkeypatch.setattr(ending, "ASKED_WAIT", 0.2)
    monkeypatch.setattr(ending, "KILL_LEAD", ending.CLOSE_WAIT)
    monkeypatch.setattr(ending, "KILL_NOTICE", 0.2)


@pytest.fixture
async def built(tmp_path: Path) -> AsyncIterator[Built]:
    made = Built(tmp_path, claude())
    yield made
    await made.hub.close()
    made.registry.close()


@pytest.fixture
async def deaf(built: Built, tmp_path: Path) -> AsyncIterator[Attached]:
    """A session whose CLI ignores SIGTERM, on no terminal at all, with its bridge attached."""
    async with deaf_cli(tmp_path) as process:
        await attached(built, process.pid)
        yield built, process


def never_goes(built: Built) -> None:
    """The kernel says of no process that it has ended, without making the close wait for that."""

    async def still_there(pid: int, timeout: float) -> bool:
        return False

    built.hub.process_ended = still_there


def left_as_it_was(built: Built) -> bool:
    entry = built.hub.entry("s-1")
    return entry.shared is not None and (
        entry.session.archived,
        str(entry.session.control),
    ) == (False, "shared")


async def refused(built: Built) -> str:
    with pytest.raises(RcError) as refusal:
        await built.hub.archive(CLOSE)
    return str(refusal.value.code)


# ---------------------------------------------------------------- the last resort


async def test_a_cli_that_ignores_sigterm_is_killed_in_the_end(
    deaf: Attached, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole way with the machine's own process table: asked first, and killed after that."""
    built, process = deaf
    sent = signals_sent(monkeypatch)
    result = await built.hub.archive(CLOSE)
    assert await process.wait() == -signal.SIGKILL
    assert sent == [(process.pid, signal.SIGTERM), (process.pid, signal.SIGKILL)]
    session = result["session"]
    assert (session["archived"], session["control"], session["state"]) == (True, "none", "stopped")


@pytest.mark.parametrize("looks", [1, 2])
async def test_a_process_that_was_given_the_pid_of_a_cli_that_went_is_never_killed(
    deaf: Attached, monkeypatch: pytest.MonkeyPatch, looks: int
) -> None:
    """The process of this test stands for the later one; the CLI had its pid for so many looks."""
    built, process = deaf
    was = standing_in(process, "claude")
    machine(monkeypatch, *([was] for _ in range(looks)), [replace(was, start="later")])
    sent = signals_sent(monkeypatch)
    result = await built.hub.archive(CLOSE)
    assert sent == [(process.pid, signal.SIGTERM)][: looks - 1]
    assert process.returncode is None
    # The CLI itself is gone, which is all the close is for.
    assert result["session"]["archived"] is True


async def test_a_process_that_has_become_another_program_is_never_signalled(
    deaf: Attached, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, process = deaf
    was = standing_in(process, "claude")
    machine(monkeypatch, [was], [replace(was, command="/usr/bin/vim")])
    sent = signals_sent(monkeypatch)
    assert await refused(built) == "unsupported"
    assert sent == []
    assert left_as_it_was(built)


@pytest.mark.parametrize("then", ["unreadable", "another program"])
async def test_a_cli_that_cannot_be_looked_at_again_is_not_killed(
    deaf: Attached, monkeypatch: pytest.MonkeyPatch, then: str
) -> None:
    built, process = deaf
    never_goes(built)
    was = standing_in(process, "claude")
    second: list[Proc] | Scan = [replace(was, command="/usr/bin/vim")]
    machine(monkeypatch, [was], [was], UNREADABLE if then == "unreadable" else second)
    sent = signals_sent(monkeypatch)
    assert await refused(built) == "conflict"
    assert sent == [(process.pid, signal.SIGTERM)]
    assert process.returncode is None
    assert left_as_it_was(built)


async def test_a_cli_that_is_still_there_after_everything_is_a_conflict(
    deaf: Attached, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, process = deaf
    never_goes(built)
    machine(monkeypatch, [standing_in(process, "claude")])
    sent = signals_sent(monkeypatch, withheld=frozenset({signal.SIGKILL}))
    before = len(built.summaries())
    assert await refused(built) == "conflict"
    assert sent == [(process.pid, signal.SIGTERM), (process.pid, signal.SIGKILL)]
    assert built.summaries()[before:] == []
    assert left_as_it_was(built)


async def test_a_take_over_leaves_a_cli_that_does_not_react_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It goes on with the conversation, so the CLI must be able to finish writing it."""
    monkeypatch.setattr(holders, "terminate", partial(procscan.terminate, deadline=0.2))
    async with deaf_cli(tmp_path) as process:
        cli_now = standing_in(process, "claude")
        machine(monkeypatch, [cli_now])
        sent = signals_sent(monkeypatch)
        assert await holders.release_holder(process.pid, cli_now.identity) is False
        assert sent == [(process.pid, signal.SIGTERM)]
        assert process.returncode is None


# ----------------------------------------------------- a CLI asked in its own way


class Quiet(Terminal):
    """A terminal whose proxy takes what it is sent and never answers."""

    async def state(self) -> TerminalState:
        await asyncio.Event().wait()
        raise AssertionError("nothing wakes it")

    async def screen(self) -> TerminalState:
        return await self.state()


@pytest.mark.parametrize(
    ("terminal", "typed"),
    [
        # `/exit` opened a dialog, which nobody is there to answer.
        (Terminal, ["/exit\r"]),
        (Quiet, []),
    ],
)
async def test_a_claude_that_exit_does_not_end_is_ended_with_a_signal(
    built: Built,
    monkeypatch: pytest.MonkeyPatch,
    terminal: type[Terminal],
    typed: list[str],
) -> None:
    process = await cli()
    try:
        window = terminal(process.pid)
        await attached(built, process.pid, window)
        machine(monkeypatch, [standing_in(process, "claude")])
        sent = signals_sent(monkeypatch)
        # A terminal that never answers must not hold the close up either.
        result = await asyncio.wait_for(built.hub.archive(CLOSE), timeout=30)
        assert window.typed == typed
        assert sent == [(process.pid, signal.SIGTERM)]
        assert result["session"]["archived"] is True
    finally:
        await stop(process)


async def test_a_pi_that_says_it_shuts_down_and_stays_is_ended_with_a_signal(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    process = await cli()
    try:
        machine(monkeypatch, [standing_in(process, "pi")])
        closes_terminals(bench.hub, monkeypatch)
        extension = await connect(bench)
        await extension.hello(pid=process.pid)
        await settle()
        sent = signals_sent(monkeypatch)

        session_id = bench.entry().session.session_id
        closing = asyncio.create_task(
            bench.hub.archive({"session_id": session_id, "archived": True})
        )
        command = await extension.receive()
        await extension.send(
            {"type": "reply", "id": command["id"], "ok": True, "data": None, "error": None}
        )
        result = await asyncio.wait_for(closing, timeout=10)
        assert sent == [(process.pid, signal.SIGTERM)]
        assert result["session"]["archived"] is True
    finally:
        await stop(process)


# ------------------------------------------------- a service that does not answer


class Unanswered(FakeRunner):
    """What the device holds at a service that takes its time to let go of it."""

    def __init__(self, channel: SessionChannel) -> None:
        super().__init__(channel)
        self.answered = asyncio.Event()

    async def shutdown(self) -> None:
        await self.answered.wait()
        await super().shutdown()


async def test_a_service_that_answers_late_holds_no_close_up_and_is_not_cut_off(
    built: Built, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def at_the_last_moment(agent: str, spec: CloseSpec) -> bool:
        spec.deadline = asyncio.get_running_loop().time()
        return True

    monkeypatch.setattr(agents, "close_terminal_in_agent", at_the_last_moment)
    await attached(built, pid=100)
    runner = Unanswered(built.hub.entry("s-1").channel)
    built.hub.entry("s-1").runner = runner
    session = (await asyncio.wait_for(built.hub.archive(CLOSE), timeout=30))["session"]
    assert (session["archived"], session["control"], session["state"]) == (True, "none", "stopped")
    assert runner.closed is False
    runner.answered.set()
    await wait_for(lambda: runner.closed)


# ------------------------------------------------------- what goes during a close


async def test_a_bridge_that_goes_during_a_close_that_fails_hands_its_session_back(
    deaf: Attached, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It used to say nothing at all then, and the row stayed `shared` with nobody behind it."""
    built, process = deaf
    never_goes(built)
    monkeypatch.setattr(hub_module, "EXIT_SETTLE", 0.0)
    machine(monkeypatch, [standing_in(process, "claude")])
    sent = signals_sent(monkeypatch, withheld=frozenset({signal.SIGTERM, signal.SIGKILL}))
    shared = built.hub.entry("s-1").shared
    assert shared is not None

    async def still_there(entry: SessionEntry) -> str:
        return "terminal"

    monkeypatch.setattr(built.hub, "_holder_control", still_there)
    closing: asyncio.Task[Any] = asyncio.create_task(built.hub.archive(CLOSE))
    await wait_for(lambda: sent)
    leaving = asyncio.create_task(built.hub.attach_closed(shared.attachment))
    with pytest.raises(RcError):
        await closing
    await leaving
    entry = built.hub.entry("s-1")
    assert entry.shared is None
    assert (str(entry.session.control), entry.session.archived) == ("terminal", False)
