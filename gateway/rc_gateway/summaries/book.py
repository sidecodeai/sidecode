"""The sessions whose summaries the gateway keeps or is making, in memory in front of the store
(A74).

One entry per session holds its row, the refresh under way and the time it has left once nothing
holds the session any more. Everything that asks reads it here, so a hook on a computer's read loop
never waits for the disk. Whatever takes a session out takes it out at once: its refresh is
cancelled, and one whose entry is gone keeps nothing, whichever await it was at.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..unseen import is_closed, is_unheld
from .status import MODEL_FAILED
from .store import SummaryRow, SummaryStore


@dataclass(eq=False)
class Refresh:
    """One piece of work that brings a session's summary up to date, shared by all who wait."""

    #: When it started or, while it waits out an interval, will start, ms.
    started_at: int
    task: asyncio.Task[None] | None = None
    #: It read the session's history to the end: only then does the next one wait an interval.
    reached_end: bool = False

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    def end(self) -> None:
        if self.task is not None:
            self.task.cancel()


@dataclass(eq=False)
class Tracked:
    session_id: str
    username: str
    device_id: str
    row: SummaryRow = field(init=False)
    #: The refresh under way, or the last one.
    refresh: Refresh | None = None
    #: Why the last refresh that failed did. Memory only: after a restart a session still backing
    #: off reads the more likely of the two, as a task board does.
    failed: str = MODEL_FAILED
    #: The end of a session nothing holds any more.
    leaving: asyncio.Task[None] | None = None

    def __post_init__(self) -> None:
        self.row = SummaryRow(self.session_id, self.username, self.device_id)

    @property
    def refreshing(self) -> bool:
        return self.refresh is not None and self.refresh.running

    def tasks(self) -> list[asyncio.Task[None]]:
        """What is under way for the session."""
        tasks = (None if self.refresh is None else self.refresh.task, self.leaving)
        return [task for task in tasks if task is not None]


class Book:
    def __init__(self, store: SummaryStore, *, forget: Callable[[str], None]) -> None:
        self._store = store
        #: Takes a session out of everything, here and wherever something was made of it.
        self._forget = forget
        self._entries: dict[str, Tracked] = {}

    def __iter__(self) -> Iterator[Tracked]:
        return iter(list(self._entries.values()))

    def get(self, session_id: str) -> Tracked | None:
        return self._entries.get(session_id)

    def entry_of(self, session: Mapping[str, Any]) -> Tracked | None:
        """The entry of a session as it was found, if it is still the same computer's, and so the
        same account's: a computer's id is never given to another."""
        entry = self._entries.get(str(session.get("session_id")))
        return entry if entry is not None and entry.device_id == session.get("device_id") else None

    def track(self, session_id: str, username: str, device_id: str) -> Tracked:
        """The session's entry, made without a summary the first time.

        One of another account or computer is dropped with all that was made of it and begun anew,
        whether or not anybody said that the session left them.
        """
        entry = self._entries.get(session_id)
        if entry is not None and (entry.username, entry.device_id) != (username, device_id):
            self._forget(session_id)
            entry = None
        if entry is None:
            entry = self._entries[session_id] = Tracked(session_id, username, device_id)
        return entry

    def load(self, row: SummaryRow) -> Tracked:
        entry = self.track(row.session_id, row.username, row.device_id)
        entry.row = row
        return entry

    def in_picture(self, session: Mapping[str, Any]) -> bool:
        """Whether a project's summary covers a session, going by what it last said of itself.

        It does while the session is neither closed nor archived and something holds it, as the
        apps list it; and, since nothing holds one for a moment whenever its computer's client
        restarts, for as long as the summary of one that was let go is still kept.
        """
        if is_closed(session):
            return False
        entry = self.entry_of(session)
        return not is_unheld(session) or (entry is not None and entry.row.summary is not None)

    def drop(self, session_id: str) -> Tracked | None:
        """Take the session out and end its work; ``None`` when it was not in."""
        entry = self._entries.pop(session_id, None)
        for task in () if entry is None else entry.tasks():
            task.cancel()
        return entry

    async def keep(self, entry: Tracked, row: SummaryRow) -> bool:
        """Keep what a refresh made of its session; False, and nothing kept, when the session left.

        One that leaves during the write ends the refresh here, and is deleted after it.
        """
        if self._entries.get(entry.session_id) is not entry:
            return False
        entry.row = row
        await self._store.write(row)
        return True
