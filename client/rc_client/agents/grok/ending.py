"""Ending the Grok Build TUI a terminal runs a session in, on Close from an app (A61, A72).

Grok's own registry names the process of every TUI while it runs, so that is the
one to end, and a session the registry no longer lists, or lists for processes
that have all ended, is in no TUI any more. A running turn is cancelled first
(`session/cancel`); once the TUI is gone, a session the device holds in the
leader is unloaded there too (`session/close`), which is safe now that no
terminal is in it.
"""

from __future__ import annotations

import asyncio
import contextlib

from ...errors import RcError
from ...procscan import Proc, runs_one_of
from ...sessions import ending
from ..registry import CloseSpec
from . import sessions as grok_sessions
from .adapter import GrokRunner

# How long a cancelled turn may take to settle before the TUI is ended anyway.
INTERRUPT_WAIT = 3.0


def runs_grok(proc: Proc) -> bool:
    return runs_one_of(proc, grok_sessions.WRITERS)


at_a_terminal = ending.on_a_terminal(runs_grok)


async def close_terminal(spec: CloseSpec) -> bool:
    proc = await _the_tui(spec.session.session_id)
    if proc is None:
        return True
    runner = spec.entry.runner
    if isinstance(runner, GrokRunner) and runner.attached and spec.session.turn is not None:
        with contextlib.suppress(TimeoutError, RcError):
            await asyncio.wait_for(runner.interrupt(), INTERRUPT_WAIT)
    return await ending.terminate(spec, proc, at_a_terminal)


async def _the_tui(session_id: str) -> Proc | None:
    """The TUI Grok's registry says is in this session, or None when it says none is.

    One that lists the session with no process to tell it by, or with several that run, does not
    say which it is.
    """
    pids = await asyncio.to_thread(_registered, session_id)
    if not pids:
        return None
    if len(pids) > 1:
        raise RcError("unsupported", ending.CANNOT)
    return await ending.the_process(pids[0], at_a_terminal)


def _registered(session_id: str) -> list[int]:
    """The processes Grok's registry has in this session that still run, 0 for one it only counts.

    A registry that cannot be read says nothing, and never that the TUI is gone.
    """
    entries, read = grok_sessions.active_entries()
    listed, read_again = grok_sessions.active_ids()
    if not (read and read_again):
        raise RcError("conflict", ending.UNREADABLE)
    mine = [entry for entry in entries if entry.session_id == session_id]
    if not mine and session_id in listed:
        # A row can be the id alone.
        return [0]
    return [entry.pid for entry in mine if entry.live or entry.pid <= 0]
