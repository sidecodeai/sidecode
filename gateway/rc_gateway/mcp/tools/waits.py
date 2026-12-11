"""``wait_for_session``: hold a request until a session's turn ends or it needs the person (A71).

The hub tells ``SessionWaits`` of every summary it indexes (``Hub.session_listeners``); a wait ends
at the first one that shows the session settled (no turn running) and different from where it
started, or at once when the session is already waiting on the person, or at the timeout. The wait
listens before it reads where the session starts, so no summary falls between the two.
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ...index import IndexedSession
from . import args as read
from .account import Account
from .reads import session_view
from .views import NEEDS_YOU

Frame = dict[str, Any]

#: States in which a turn is still going; every other one ends a wait.
BUSY_STATES = frozenset({"starting", "running"})
WAIT_MESSAGES = 10
#: Addendum 4: a wait lasts at most 50 s and the whole call ends within 55 s, well inside a
#: reverse proxy's default 60 s read timeout; the history read after the wait gets what is left.
WAIT_DEFAULT_SECONDS = 45
WAIT_MAX_SECONDS = 50
CALL_SECONDS = 55.0
MIN_READ_SECONDS = 3.0


class Updates:
    """The summaries one session reports while a wait listens."""

    def __init__(self) -> None:
        self.queue: asyncio.Queue[IndexedSession] = asyncio.Queue()

    async def settled(self, start: Frame, timeout: float) -> bool:
        """Whether the session settled somewhere new before ``timeout`` seconds passed."""
        if start.get("state") in NEEDS_YOU:
            return False
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                indexed = await asyncio.wait_for(self.queue.get(), timeout=remaining)
            except TimeoutError:
                return False
            if indexed.state not in BUSY_STATES and _moved(start, indexed.summary):
                return True
        return False


class SessionWaits:
    def __init__(self) -> None:
        self._waiting: defaultdict[str, set[Updates]] = defaultdict(set)

    def on_session(self, indexed: IndexedSession) -> None:
        """The hub's listener: runs on a device's read loop and only touches memory."""
        for updates in self._waiting.get(indexed.session_id, ()):
            updates.queue.put_nowait(indexed)

    @contextmanager
    def watching(self, session_id: str) -> Iterator[Updates]:
        updates = Updates()
        self._waiting[session_id].add(updates)
        try:
            yield updates
        finally:
            listeners = self._waiting[session_id]
            listeners.discard(updates)
            if not listeners:
                del self._waiting[session_id]

    @property
    def watched(self) -> int:
        return sum(len(items) for items in self._waiting.values())


async def wait_for_session(account: Account, waits: SessionWaits, args: Frame) -> Frame:
    started = time.monotonic()
    session_id = str((await account.session(args.get("session_id")))["session_id"])
    timeout = read.integer(
        args, "timeout_seconds", default=WAIT_DEFAULT_SECONDS, low=1, high=WAIT_MAX_SECONDS
    )
    with waits.watching(session_id) as updates:
        start = await account.session(session_id)
        changed = await updates.settled(start, timeout)
    left = max(MIN_READ_SECONDS, CALL_SECONDS - (time.monotonic() - started))
    view = await session_view(
        account, await account.session(session_id), WAIT_MESSAGES, read_seconds=left
    )
    view["changed"] = changed
    return view


def _moved(before: Frame, after: Frame) -> bool:
    return any(before.get(name) != after.get(name) for name in ("state", "last_seq", "updated_at"))
