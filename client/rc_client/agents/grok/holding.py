"""Whether a terminal has a Grok session open, for one the update-log mirror does not follow (A81).

Grok's registry lists a session for as long as a TUI is in it. Without a registry the processes that
write the session's log are asked for, as the mirror does.
"""

from __future__ import annotations

import asyncio

from ...procscan import file_writers
from ..holding import NOBODY, UNKNOWN, Holding
from . import runtime, sessions


async def terminal_holding(session_id: str, path: str | None) -> Holding:
    log = path or await asyncio.to_thread(_log_of, session_id)
    registered = await asyncio.to_thread(_registered, session_id)
    if registered is not None:
        return Holding(True, log) if registered else NOBODY
    if log is None:
        return NOBODY
    writers = await file_writers(sessions.WRITERS)
    if not writers.complete:
        return UNKNOWN
    return Holding(True, log) if writers.of(log) else NOBODY


def _registered(session_id: str) -> bool | None:
    """Whether the registry has a TUI in this session that still runs; None without a registry.

    A row can name no process, and then says only that there is one.
    """
    entries, read = sessions.active_entries()
    listed, read_again = sessions.active_ids()
    if not (read and read_again):
        return None
    mine = [entry for entry in entries if entry.session_id == session_id]
    if not mine:
        return session_id in listed
    return any(entry.live or entry.pid <= 0 for entry in mine)


def _log_of(session_id: str) -> str | None:
    found = runtime.sessions_dir().glob(f"*/{session_id}/{sessions.UPDATES}")
    return next(map(str, found), None)
