"""Ending the Codex TUI a terminal runs a session in, on Close from an app (A61, A72).

A TUI with its own app-server writes its thread's rollout, so the rollout's one
writer is the process to end, and a rollout nobody writes any more is in no TUI.
A TUI on the shared daemon holds no rollout, and the daemon says neither who is
attached nor that a TUI has gone. `_a_terminal_thread_s` has the rule for a thread
a terminal started: a TUI that is certainly in it is ended, and otherwise none is
and the thread is closed all the same, for its TUI may be long gone. A thread this
device started is in a TUI only when a terminal is known to be in it and one TUI
names it on its command line and has not gone on; otherwise nothing in a terminal
is ended and the thread is closed as the device closes its own (A70). A running
turn is interrupted first, a TUI or none. The thread itself is never archived for a
TUI the terminal started: it stays in `codex resume`.
"""

from __future__ import annotations

import asyncio
import contextlib

from ... import procscan
from ...errors import RcError
from ...procscan import Proc, runs_one_of
from ...sessions import ending
from ..registry import CloseSpec
from . import rollouts
from .daemon import terminals, threads
from .daemon.session import CodexDaemonSession
from .holding import in_terminals

# How long the interrupted turn may take to settle before the TUI is ended anyway.
INTERRUPT_WAIT = 3.0
# What a TUI is started with to go to an old thread, or to a copy of one.
FOR_AN_OLD_THREAD = frozenset({"resume", "fork", "agents"})
# What can give a TUI an app-server of its own: then it is in none of the daemon's threads.
FOR_AN_OWN_SERVER = frozenset(
    {
        "--no-daemon",
        "-p",
        "--profile",
        "-c",
        "--config",
        "--strict-config",
        "--cloud",
        "--remote",
        "--dangerously-bypass-hook-trust",
    }
)
# How long after its start a TUI opens a thread of its own at the latest, in milliseconds.
OPENS_WITHIN = 10_000


def runs_codex(proc: Proc) -> bool:
    return runs_one_of(proc, rollouts.WRITERS)


at_a_terminal = ending.on_a_terminal(runs_codex)


async def close_terminal(spec: CloseSpec) -> bool:
    runner = spec.entry.runner
    if isinstance(runner, CodexDaemonSession):
        proc = await _the_tui(spec, runner)
        if runner.busy:
            # The turn runs in the daemon, not in the TUI: ending the TUI would not stop it.
            # With no TUI to end it is stopped here all the same, while the runner is still
            # the session's and hears the turn end (A70).
            with contextlib.suppress(TimeoutError, RcError):
                await asyncio.wait_for(runner.interrupt(), INTERRUPT_WAIT)
        if proc is None:
            return True
        return await ending.terminate(spec, proc, terminals.looks_like_a_tui)
    proc = await _the_writer(spec)
    return proc is None or await ending.terminate(spec, proc, at_a_terminal)


async def _the_writer(spec: CloseSpec) -> Proc | None:
    """The TUI that writes the thread's rollout now, or None when nobody does any more.

    The last scan's answer is as old as the scan: its process may have gone since, or have moved
    to another thread, whose rollout it writes instead.
    """
    entry = spec.entry
    if entry.transcript is None:
        return await ending.the_process(entry.holder_pid, at_a_terminal, entry.holder_identity)
    writers = await procscan.file_writers(rollouts.WRITERS)
    if not writers.complete:
        raise RcError("conflict", ending.UNREADABLE)
    procs, daemon = writers.of(entry.transcript), spec.codex_daemon
    if daemon is not None and daemon.ready:
        procs = in_terminals(procs)
    if not procs:
        return None
    if len(procs) > 1:
        raise RcError("unsupported", ending.CANNOT)
    return await ending.the_process(procs[0].pid, at_a_terminal, procs[0].identity)


async def _the_tui(spec: CloseSpec, runner: CodexDaemonSession) -> Proc | None:
    """The TUI the thread is in, as far as the device can tell exactly, checked before it is ended.

    None is a TUI that is gone, or nobody can tell which it is: the close then ends no process.
    """
    scan = await terminals.scan_terminals()
    if not scan.complete:
        raise RcError("conflict", ending.UNREADABLE)
    if spec.session.origin == "remote":
        return await _a_launched_thread_s(scan, spec, runner)
    return await _a_terminal_thread_s(scan, spec)


async def _a_launched_thread_s(
    scan: terminals.TerminalScan, spec: CloseSpec, runner: CodexDaemonSession
) -> Proc | None:
    """A thread this device started is in a TUI only on positive identification (A70).

    A terminal must be known to be in the thread now, and one TUI must name it
    on its command line. Neither is proof: a TUI started with `codex resume <id>`
    can move to another thread with `/new`, `/resume` or `/fork` and still carry
    the old id, and the thread it left is held to be in a terminal until another
    one there takes its place. So nothing may say that the TUI has gone on.
    """
    if not runner.terminal_holds:
        return None
    named = _naming(scan, spec.session.session_id)
    if len(named) > 1:
        raise RcError("unsupported", ending.CANNOT)
    if not named or not _stayed(named[0], scan, spec):
        return None
    return await _still_there(named[0])


async def _a_terminal_thread_s(scan: terminals.TerminalScan, spec: CloseSpec) -> Proc | None:
    """The TUI that is certainly in a thread a terminal started, or None (A61, A72).

    It went into the thread as it started, and has stayed. A TUI started with `codex resume <id>`
    names its thread, wherever it runs. Where none names this one, the only TUI in the thread's
    directory is the one if it opened the thread as it started. Either can have gone on to another
    with `/new` or `/resume`, and has stayed as far as anything says if no other thread it could be
    in was opened or used since it was started.

    Of two that name the thread the device cannot say which it is, and the close is refused.
    Everything else ends no process: no TUI is there, or nobody can tell which one it is. The
    thread is closed all the same, for its own TUI may be long gone, and the next message typed in
    it brings its row back.
    """
    named = _naming(scan, spec.session.session_id)
    if len(named) > 1:
        raise RcError("unsupported", ending.CANNOT)
    tui = named[0] if named else scan.only(spec.session.cwd)
    if tui is None or not (named or _opened(tui, spec.session.session_id)):
        return None
    return await _still_there(tui) if _stayed(tui, scan, spec) else None


def _opened(tui: Proc, thread_id: str) -> bool:
    """Whether a TUI opened the thread as it started; one started for an old thread opened none."""
    words = {word.partition("=")[0] for word in tui.argv[1:]}
    if words & (FOR_AN_OLD_THREAD | FOR_AN_OWN_SERVER):
        return False
    started, opened = procscan.started_at(tui), threads.opened_at(thread_id)
    return started is not None and opened is not None and 0 <= opened - started <= OPENS_WITHIN


def _stayed(tui: Proc, scan: terminals.TerminalScan, spec: CloseSpec) -> bool:
    """Whether nothing says that a TUI has gone on to another thread since it was started.

    One that names its thread can run in another directory, and may go on in either.
    """
    started, daemon = procscan.started_at(tui), spec.codex_daemon
    if started is None or daemon is None:
        return False
    cwds = [spec.session.cwd, *(cwd for cwd, tuis in scan.tuis.items() if tui in tuis)]
    return not any(daemon.another_since(spec.session.session_id, cwd, started) for cwd in cwds)


async def _still_there(tui: Proc) -> Proc | None:
    return await ending.the_process(tui.pid, terminals.looks_like_a_tui, tui.identity)


def _naming(scan: terminals.TerminalScan, thread_id: str) -> list[Proc]:
    """The TUIs started to resume this thread by its id; `codex fork <id>` opens another one."""
    return [
        proc
        for procs in scan.tuis.values()
        for proc in procs
        if thread_id in proc.argv and "resume" in proc.argv[: proc.argv.index(thread_id)]
    ]
