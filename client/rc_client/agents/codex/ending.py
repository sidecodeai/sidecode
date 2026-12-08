"""Ending the Codex TUI a terminal runs a session in, on Close from an app (A61).

A TUI with its own app-server writes its thread's rollout, so the rollout's one
writer is the process to end. A TUI on the shared daemon holds no rollout, and
the daemon says nothing of who is attached: the process the device can name is
the TUI whose command line resumes the thread by its id, or else, for a thread a
terminal started, the one Codex TUI running in the thread's directory, and with
two or more there it cannot tell which, so the session is not its to close. A
thread this device started is in a TUI only when a terminal is known to be in it
and one TUI's command line names it; otherwise nothing in a terminal is ended
and the thread is closed as the device closes its own (A70). A running turn is
interrupted first. The thread itself is never archived for a TUI the terminal
started: it stays in `codex resume`.
"""

from __future__ import annotations

import asyncio
import contextlib
import re

from ...errors import RcError
from ...procscan import Proc, runs_one_of
from ...sessions import ending
from ..registry import CloseSpec
from . import rollouts
from .daemon import terminals
from .daemon.session import CodexDaemonSession

# How long the interrupted turn may take to settle before the TUI is ended anyway.
INTERRUPT_WAIT = 3.0
# A thread id as `codex resume <id>` takes it.
THREAD_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def runs_codex(proc: Proc) -> bool:
    return runs_one_of(proc, rollouts.WRITERS)


async def close_terminal(spec: CloseSpec) -> bool:
    entry = spec.entry
    runner = entry.runner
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
    proc = await ending.the_process(entry.holder_pid, runs_codex)
    if proc is None:
        return True
    if entry.holder_identity is not None and proc.identity != entry.holder_identity:
        raise RcError("unsupported", ending.CANNOT)
    return await ending.terminate(spec, proc, runs_codex)


async def _the_tui(spec: CloseSpec, runner: CodexDaemonSession) -> Proc | None:
    """The TUI the thread is in, as far as the device can tell exactly, checked before it is ended.

    None is a TUI that is gone, or a thread this device started that no TUI is
    known to be in: the close then ends no process.
    """
    scan = await terminals.scan_terminals()
    if not scan.complete:
        raise RcError("conflict", ending.UNREADABLE)
    if spec.session.origin == "remote":
        return await _a_launched_thread_s(scan, spec.session.session_id, runner)
    return await _a_terminal_thread_s(scan, spec.session.session_id, spec.session.cwd)


async def _a_launched_thread_s(
    scan: terminals.TerminalScan, thread_id: str, runner: CodexDaemonSession
) -> Proc | None:
    """A thread this device started is in a TUI only on positive identification (A70).

    A terminal must be known to be in the thread now, and one TUI must name it
    on its command line. A command line is not proof on its own: a TUI started
    with `codex resume <id>` can move to another thread with `/new`, `/resume`
    or `/fork` and still carry the old id.
    """
    if not runner.terminal_holds:
        return None
    named = _naming(scan, thread_id)
    if len(named) > 1:
        raise RcError("unsupported", ending.CANNOT)
    if not named:
        return None
    return await ending.the_process(named[0].pid, terminals.looks_like_a_tui)


async def _a_terminal_thread_s(
    scan: terminals.TerminalScan, thread_id: str, cwd: str
) -> Proc | None:
    """A thread a terminal started (A61).

    A TUI started with `codex resume <id>` names its thread on its command line,
    and one naming this thread is the one, wherever it runs. Otherwise the one
    TUI in the thread's directory is taken, unless it names another thread; with
    none there, or several, the device cannot say which it is.
    """
    named = _naming(scan, thread_id)
    if len(named) > 1:
        raise RcError("unsupported", ending.CANNOT)
    only = named[0] if named else scan.only(cwd)
    if only is None or (not named and _names_a_thread(only)):
        raise RcError("unsupported", ending.CANNOT)
    return await ending.the_process(only.pid, terminals.looks_like_a_tui)


def _naming(scan: terminals.TerminalScan, thread_id: str) -> list[Proc]:
    """The TUIs whose command line carries this thread's id."""
    return [proc for procs in scan.tuis.values() for proc in procs if thread_id in proc.argv]


def _names_a_thread(proc: Proc) -> bool:
    """Whether a TUI's command line resumes a thread by its id."""
    return any(THREAD_ID.fullmatch(token) for token in proc.argv[1:])
