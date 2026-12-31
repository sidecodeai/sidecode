"""Close for a session a terminal holds: ending its CLI from an app (A61, A72).

`session.archive` with `archived: true` on a `terminal` or `shared` row asks the
device to quit the agent in that terminal. The agent's own adapter decides how,
and whether it can at all: a CLI it cannot tell apart from another one, or one an
IDE runs in a panel, is `unsupported` and nothing is touched. Codex's shared
daemon is the exception: a window that is not certainly in the thread is left
alone and the session filed, unless two windows name the thread. Where the adapter
can, the turn is interrupted, the CLI ended, and the device waits at most
`CLOSE_WAIT` for the process to be gone. Only then is the session filed, in one
publish: `archived`, `control: "none"` and `state: "stopped"` together, exactly as
A39's close ends. A CLI still there at the deadline is `conflict`, and nothing is
published.

A session whose terminal is gone has nothing left to end: once a complete look
finds no process that could be in it, it is filed all the same. A look that
could not be completed is `conflict`, and is never taken for that answer.

While a close runs, what the CLI going away would normally say — a bridge
closing, a scan that finds no holder, a pi extension saying goodbye, a daemon
or leader table — says nothing of the session: `SessionEntry.ending` holds it
back, so the one publish at the end is the whole story.

The parts every adapter shares are here: the look at the process before it is
signalled, which has to be alive, this user's and what the adapter expects; the
time a CLI has to quit in its own way; and the signals. SIGTERM goes through
`procscan.terminate`. A CLI can be wedged for good, with nobody left who could
type into it, so one that has not reacted `KILL_LEAD` before the deadline is
looked at once more in the same way and killed. Only Close does that, on the
person's word that the CLI must end: Take over goes on with the conversation,
and leaves the CLI the time to save it.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from .. import exits, procscan
from ..errors import RcError
from ..logging_setup import logger
from ..procscan import Proc
from .queue import forget

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from ..agents.base import SessionRunner
    from ..agents.registry import CloseSpec
    from .hub import SessionEntry, SessionHub

log = logger("rc_client.ending")

# How long the whole close may take, from the first look at the process.
CLOSE_WAIT = 10.0
# How much of that a CLI has that is asked to quit in its own way, before it is signalled: what it
# was asked can end in a dialog of its own, which nobody may be there to answer.
ASKED_WAIT = 4.0
# How long before the deadline a CLI that did not react to SIGTERM is killed. One that is stuck
# writing to a terminal nobody reads takes most of a second to go even then.
KILL_LEAD = 2.0
# How long it has had by then at the least, when SIGTERM went out late.
KILL_NOTICE = 1.0
# What `ps` says on macOS for a process that has ended and whose parent has not asked after it.
DEFUNCT = "<defunct>"
CANNOT = "this session can't be closed from here; close it in its terminal"
TOO_SLOW = "the terminal did not quit in time; try again in a moment"
UNREADABLE = "could not tell what this session's terminal is running; try again in a moment"
# How much longer the next message of a session waits for a close that was late.
LEAVING_WAIT = 8.0
STILL_CLOSING = "the agent is still closing this session; try again in a moment"

Expect = Callable[[Proc], bool]

# What is still letting go of a session after its close; asyncio itself keeps no task alive.
_letting_go: set[asyncio.Task[None]] = set()


def holds_terminal(entry: SessionEntry) -> bool:
    """Whether a terminal holds the session, so Close has to end its CLI (A61)."""
    return entry.shared is not None or entry.session.control in {"terminal", "shared"}


async def close_terminal(hub: SessionHub, entry: SessionEntry) -> bool:
    """End the CLI a terminal runs the session in, then file the session, or refuse.

    Under the session's lock, so no message is injected or typed while the CLI is
    being ended. `unsupported` and `conflict` leave the session as it was. False when
    no terminal holds it any more once the lock is free: another close was first, or
    the terminal has let go of it.
    """
    from ..agents.registry import CloseSpec

    session = entry.session
    info = hub.agent_info(session.agent)
    if "close_terminal" not in info.capabilities:
        raise RcError("unsupported", CANNOT)
    loop = asyncio.get_running_loop()
    async with entry.lock:
        if not holds_terminal(entry):
            return False
        entry.ending = True
        entry.channel.closing = True
        try:
            spec = CloseSpec(
                entry=entry,
                shared=hub.shared,
                deadline=loop.time() + CLOSE_WAIT,
                process_ended=hub.process_ended,
                codex_daemon=hub.codex_daemon,
                grok_leader=hub.grok_leader,
            )
            if not await _end_in_agent(spec):
                log.warning(
                    "a terminal CLI did not quit in time after a close", agent=session.agent
                )
                raise RcError("conflict", TOO_SLOW)
            await _file(hub, entry, spec.deadline)
        finally:
            entry.ending = False
            entry.channel.closing = False
    await entry.channel.publish_summary()
    return True


async def _end_in_agent(spec: CloseSpec) -> bool:
    """The adapter's part of the close, which is over at the deadline whatever it waits for."""
    from ..agents.registry import close_terminal_in_agent

    try:
        async with asyncio.timeout_at(spec.deadline):
            return await close_terminal_in_agent(spec.session.agent, spec)
    except TimeoutError:
        return False


async def _file(hub: SessionHub, entry: SessionEntry, deadline: float) -> None:
    """The CLI is gone: let go of everything held for it and record the close, unpublished yet.

    What the device held for the terminal goes without a word: its prompts
    expire, the attachment is dropped. A runner it kept on somebody else's
    process ends the way A39 ends one — a Codex thread the device created is
    archived in Codex, a terminal's is only let go of (A58), a Grok session is
    unloaded from the leader — now that no terminal is in it. Messages held for
    the session are discarded, never sent (A39).
    """
    session = entry.session
    if entry.shared is not None:
        await hub.shared.ended(entry)
    runner, entry.runner = entry.runner, None
    session.control = "none"
    if runner is not None:
        await let_go(entry, runner, deadline)
    entry.holder_pid = None
    entry.holder_identity = None
    entry.closed_at = hub.monotonic()
    session.held = False
    session.archived = True
    session.state = "stopped"
    session.state_detail = None
    session.turn = None
    held, entry.queue = entry.queue, []
    for item in held:
        await forget(item)
    if held:
        await entry.channel.publish_queue(hub.queue_snapshot(entry))


async def let_go(entry: SessionEntry, runner: SessionRunner, deadline: float) -> None:
    """End what the device holds of a closed session: its agent's process, or its part in one.

    An agent that does not answer is not waited for past the deadline. It is not cut off then
    either, which would leave the device attached to a session that is closed, or the agent at
    work in it: the rest of it goes on by itself (`has_left`).
    """
    going = entry.leaving = asyncio.create_task(runner.shutdown())
    _letting_go.add(going)
    going.add_done_callback(_has_let_go)
    left = deadline - asyncio.get_running_loop().time()
    _, late = await asyncio.wait({going}, timeout=max(0.0, left))
    if late:
        log.warning("letting go of a closed session takes longer than its close")


def _has_let_go(going: asyncio.Task[None]) -> None:
    _letting_go.discard(going)
    if not going.cancelled() and (exc := going.exception()) is not None:
        log.warning("letting go of a closed session failed", error=str(exc)[:200])


async def has_left(entry: SessionEntry) -> None:
    """Wait for the rest of a close that was late, before the session gets another runner.

    The two would share what the first one still lets go of: the thread's subscription in Codex's
    daemon, the route from Grok's leader, the transcript two processes of Claude would write.
    """
    if entry.leaving is None:
        return
    _, late = await asyncio.wait({entry.leaving}, timeout=LEAVING_WAIT)
    if late:
        raise RcError("conflict", STILL_CLOSING)
    entry.leaving = None


def on_a_terminal(runs: Expect) -> Expect:
    """This program on a terminal: a CLI without one is an IDE's in a panel, or a service."""

    def expected(proc: Proc) -> bool:
        return proc.has_tty and runs(proc)

    return expected


async def the_process(
    pid: int | None, expect: Expect, identity: tuple[int, str] | None = None
) -> Proc | None:
    """The live process `pid` when it is one this device may end, or None when it is gone.

    `expect` says what the CLI looks like, the terminal it runs at included (`on_a_terminal`).
    A process that does not look like it, or is another user's, is `unsupported`; an unknown pid
    is not a process the device can name, so the session cannot be closed from here either.
    `identity` is the process the device means, when it knows more than the pid: another one with
    that pid says that this one is gone. So is one that has ended and only waits to be reaped, and
    one that has ended by the time its owner is asked for.
    """
    if pid is None or pid <= 0:
        raise RcError("unsupported", CANNOT)
    scan = await procscan.scan_processes()
    if not scan.complete:
        raise RcError("conflict", UNREADABLE)
    proc = next((candidate for candidate in scan.procs if candidate.pid == pid), None)
    if proc is None or proc.command == DEFUNCT:
        return None
    if identity is not None and proc.identity != identity:
        return None
    if not expect(proc):
        raise RcError("unsupported", CANNOT)
    owner = await asyncio.to_thread(procscan.process_uid, pid)
    if owner is None:
        if exits.alive(pid):
            raise RcError("conflict", UNREADABLE)
        return None
    if owner != os.getuid():
        raise RcError("unsupported", CANNOT)
    return proc


async def quits(spec: CloseSpec, pid: int, asking: Awaitable[bool]) -> bool:
    """Whether the CLI is gone within `ASKED_WAIT` of being asked to quit in its own way.

    `asking` says whether it could be asked at all, and has the same time for it: a proxy or an
    extension that has gone quiet must not use up what the signals after it need.
    """
    loop = asyncio.get_running_loop()
    until = min(spec.deadline, loop.time() + ASKED_WAIT)
    try:
        async with asyncio.timeout_at(until):
            if not await asking:
                return False
    except TimeoutError:
        return False
    return await spec.process_ended(pid, max(0.0, until - loop.time()))


async def terminate(spec: CloseSpec, proc: Proc, expect: Expect) -> bool:
    """SIGTERM the process, SIGKILL it when it does not react, and say whether it is gone in time.

    `procscan.terminate` checks identity, owner and shape once more right before its signal. What
    is still there `KILL_LEAD` before the deadline is looked at again as before any signal, so only
    the very process that was asked to go is ever killed. One that cannot be looked at then is
    left to go by itself.
    """
    loop = asyncio.get_running_loop()
    kill_at = max(spec.deadline - KILL_LEAD, loop.time() + KILL_NOTICE)
    unchanged = False

    def expected(candidate: Proc) -> bool:
        nonlocal unchanged
        unchanged = expect(candidate)
        return unchanged

    left = kill_at - loop.time()
    if await procscan.terminate(proc.pid, proc.identity, deadline=left, expect=expected):
        return True
    # It gives up on a process it has signalled only when its time is up.
    signalled = unchanged and loop.time() >= kill_at
    try:
        gone = await the_process(proc.pid, expect, proc.identity) is None
    except RcError:
        if not signalled:
            raise
        return await wait(spec, proc.pid)
    if gone or not signalled:
        return gone
    log.warning("a terminal CLI did not react to a close and is killed", agent=spec.session.agent)
    with contextlib.suppress(OSError):
        os.kill(proc.pid, signal.SIGKILL)
    return await wait(spec, proc.pid)


async def wait(spec: CloseSpec, pid: int) -> bool:
    """Whether the process is gone by the close's deadline."""
    left = spec.deadline - asyncio.get_running_loop().time()
    return await spec.process_ended(pid, max(0.0, left))
