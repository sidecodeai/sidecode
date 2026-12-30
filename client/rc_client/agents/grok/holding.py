"""Whether a terminal has a Grok session open, for one the update-log mirror does not follow (A81).

Grok's registry has a session for as long as a TUI is in it, but not every TUI writes one, and one
that crashed leaves its row. So it is believed when it says that somebody is there, and otherwise
the processes that write the session's log are asked for, as the mirror does.
"""

from __future__ import annotations

from ...procscan import file_writers
from ...rounds import own_thread
from ..holding import NOBODY, THREAD, UNKNOWN, Holding
from . import runtime, sessions


async def terminal_holding(session_id: str, path: str | None) -> Holding:
    log = path or await own_thread(THREAD, _log_of, session_id)
    active, _ = await own_thread(THREAD, sessions.active_ids)
    if session_id in active:
        return Holding(True, log)
    if log is None:
        return NOBODY
    writers = await file_writers(sessions.WRITERS)
    if not writers.complete:
        return UNKNOWN
    return Holding(True, log) if writers.of(log) else NOBODY


def _log_of(session_id: str) -> str | None:
    found = runtime.sessions_dir().glob(f"*/{session_id}/{sessions.UPDATES}")
    return next(map(str, found), None)
