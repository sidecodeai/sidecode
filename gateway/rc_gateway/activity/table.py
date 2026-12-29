"""The sessions whose activity is kept, and which of them make room for the next (A73).

Each account has a room of its own: when it is full, the session of that account that was quiet
longest goes, and no account can push out another's lines however many sessions it has. The limit on
the whole table only bounds the memory, far above what the accounts of one gateway use.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass

from .reader import SessionReader

MAX_SESSIONS_PER_ACCOUNT = 256
MAX_SESSIONS = 16_384


@dataclass(eq=False)
class Entry:
    owner: str
    device_id: str
    reader: SessionReader
    #: The session was archived. The entry stays, so that the last words of a session being closed
    #: do not bring its line back.
    archived: bool = False
    #: The line changed and no frame has said so. A frame that carries a whole session may have
    #: shown some apps the change already, so nothing here is compared with what was sent last.
    owed: bool = False
    #: When the next paced change may go out.
    next_at: float = 0.0
    pacer: asyncio.Task[None] | None = None


class ActivityTable:
    def __init__(
        self, *, per_account: int = MAX_SESSIONS_PER_ACCOUNT, in_all: int = MAX_SESSIONS
    ) -> None:
        self._per_account = per_account
        self._in_all = in_all
        #: By session, the one that was quiet longest first, and the same order for each account.
        self._entries: OrderedDict[str, Entry] = OrderedDict()
        self._accounts: dict[str, OrderedDict[str, None]] = {}

    def get(self, session_id: str) -> Entry | None:
        return self._entries.get(session_id)

    def enter(self, session_id: str, entry: Entry) -> Entry:
        self.drop(session_id)
        if len(self._accounts.get(entry.owner, ())) >= self._per_account:
            self.drop(next(iter(self._accounts[entry.owner])))
        if len(self._entries) >= self._in_all:
            self.drop(next(iter(self._entries)))
        self._entries[session_id] = entry
        self._accounts.setdefault(entry.owner, OrderedDict())[session_id] = None
        return entry

    def touch(self, session_id: str) -> None:
        """The session was active just now."""
        entry = self._entries[session_id]
        self._entries.move_to_end(session_id)
        self._accounts[entry.owner].move_to_end(session_id)

    def drop(self, session_id: str) -> None:
        entry = self._entries.pop(session_id, None)
        if entry is None:
            return
        account = self._accounts[entry.owner]
        del account[session_id]
        if not account:
            del self._accounts[entry.owner]

    def clear(self) -> None:
        self._entries.clear()
        self._accounts.clear()
