"""The project summaries as the gateway runs them (A74).

A connected app's call is the only thing that starts any work. The tool
(``mcp/tools/projects.py``) finds the sessions of a project, has them brought up to date here for
as long as the call can wait, and reads back how far each summary goes. What takes a summary away
comes from elsewhere and counts at once: the hub's hooks for a session that was closed, archived
or removed, and the routes for a computer or an account.

The hooks run on a computer's read loop, so they only touch memory; the store's own thread does
what is left of it on the disk.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
from collections import Counter
from collections.abc import Sequence
from typing import Any

from ..board.policy import BoardPolicy
from ..index import IndexedSession
from ..logging import logger
from ..unseen import is_unheld
from .around import Around
from .book import Book, Tracked
from .calls import ModelCalls
from .folders import Project
from .limits import LET_GO_SECONDS, SESSIONS_PER_PROJECT
from .overview import Kept, Overviews
from .refresh import Refresher
from .runs import Runs, Session, last_seq
from .status import BEHIND, CURRENT, UPDATING, Held, Standing
from .store import SummaryRow, SummaryStore

log = logger("rc_gateway.summaries")

#: How often one call waits for its project's work: for the piece that was under way when it came,
#: and for the next one, which has what the call brought itself.
ROUNDS = 2


class SummaryService:
    def __init__(self, around: Around, store: SummaryStore, policy: BoardPolicy) -> None:
        self._around = around
        self._store = store
        self._policy = policy
        self._book = Book(store, forget=self._forget)
        self._calls = ModelCalls(policy, around.now_ms)
        self._refresher = Refresher(around, self._book, self._calls, forget=self._forget)
        self._overviews = Overviews(around, self._book, self._calls)
        self._runs = Runs(around, self._book, self._refresher, self._overviews)
        #: How often each account's work was ended, kept for a deleted account too, and whether the
        #: gateway's was. Nothing is begun after that for a call that came before.
        self._ends: Counter[str] = Counter()
        self._stopped = False

    # ---- lifecycle ----

    async def start(self) -> None:
        """Take up what is kept and still counts, and delete the rest."""
        stored = await self._store.load()
        gone = [row.session_id for row in stored if not await self._taken_up(row)]
        await self._store.discard_all(gone)
        self._around.host.session_listeners.append(self.on_session)
        self._around.host.session_drop_listeners.append(self.on_session_dropped)
        log.info("project summaries ready", sessions=len(stored) - len(gone), gone=len(gone))

    async def _taken_up(self, row: SummaryRow) -> bool:
        """Whether a stored summary is still one of an open session of its account.

        One that nothing holds counts as closed here, since nobody knows any more how much of its
        fifteen minutes is left.
        """
        account = await self._around.host.session_account(row.session_id)
        indexed = await self._around.sessions.get(row.session_id)
        if indexed is None or account != (row.device_id, row.username):
            return False
        if not self._book.in_picture(indexed.summary):
            return False
        self._book.load(row)
        return True

    async def stop(self) -> None:
        """End everything under way; what is kept is taken up again at the next start."""
        self._stopped = True
        host = self._around.host
        with contextlib.suppress(ValueError):
            host.session_listeners.remove(self.on_session)
            host.session_drop_listeners.remove(self.on_session_dropped)
        # The model may take longer than the gateway has, so no call is only waited for. Nor does
        # one that was ended lead to another: overviews are made of the book, which is empty by
        # the time anybody hears of it.
        tasks: list[asyncio.Task[Any]] = [*self._overviews.end_all(), *self._runs.end_all()]
        for entry in self._book:
            tasks.extend(entry.tasks())
            self._book.drop(entry.session_id)
        await asyncio.gather(*tasks, return_exceptions=True)
        await self._calls.close()
        await self._store.close()

    # ---- a call ----

    async def refusal(self, username: str) -> str | None:
        """Why the account may have no summaries, as far as the gateway knows by itself, or
        ``None``. Asked once a call, before anything is looked up for it."""
        return await self._policy.quick(username)

    def deadline(self, seconds: int) -> int:
        """When a call that began just now and waits ``seconds`` has to answer, ms."""
        return self._around.now_ms() + seconds * 1000

    def ends(self, username: str) -> int:
        """How often the account's work was ended so far, which a call asks as it comes."""
        return self._ends[username]

    def _ended_since(self, username: str, ends: int) -> bool:
        return self._stopped or self._ends[username] != ends

    def in_picture(self, session: Session) -> bool:
        return self._book.in_picture(session)

    async def bring_up_to_date(
        self, project: Project, sessions: Sequence[Session], until: int, ends: int
    ) -> bool:
        """Refresh what is due of the sessions' summaries, as a call has just found them, and
        write the project's overview. ``ends`` is what it was as the call came: nothing is begun
        for one that was there before its account's work, or the gateway's, was ended.

        True once nothing more can be done now, False when there is more to do: at ``until`` (ms),
        while the work goes on, or once it was ended.
        """
        for _ in range(ROUNDS):
            if self._ended_since(project.username, ends):
                break
            run = self._runs.join(project, sessions, until)
            if run is None:
                break
            await self._runs.wait(run, until)
            if not run.finished:
                return False
            sessions = [session for session in sessions if self._book.entry_of(session)]
            if self._around.now_ms() >= until:
                break
        return not self._ended_since(project.username, ends)

    def standing(self, session: Session) -> Standing | None:
        """How far the session's summary goes, for a call that found it as ``session``; ``None``
        when it left since."""
        entry = self._book.entry_of(session)
        if entry is None:
            return None
        row, target = entry.row, last_seq(session)
        made_at = None if row.summary is None else row.updated_at
        if not row.is_due(target):
            return Standing(row.summary, made_at, CURRENT, 100)
        percent = min(99, row.reached * 100 // target)
        held = None if entry.refreshing else self._refresher.held(entry)
        if held is None:
            return Standing(row.summary, made_at, UPDATING, percent)
        return Standing(row.summary, made_at, BEHIND, percent, *self._told(held))

    def _told(self, held: Held) -> tuple[str, int | None]:
        """What a caller is told of it: the reason, and in how many seconds to ask again."""
        if held.until is None:
            return held.reason, None
        return held.reason, max(1, math.ceil((held.until - self._around.now_ms()) / 1000))

    def overview(self, project: Project, sessions: Sequence[Session]) -> Kept | None:
        """The project's overview, if all it holds something of are still among its ``sessions``.

        Where none was written yet and a single session has a summary, that is the overview, as it
        is now.
        """
        kept = self._overviews.get(project)
        if kept is None or not kept.of_several:
            self._runs.settled(project, sessions[:SESSIONS_PER_PROJECT])
            kept = self._overviews.get(project)
        open_now = {str(session["session_id"]) for session in sessions}
        return kept if kept is not None and kept.session_ids <= open_now else None

    def overview_held(self, project: Project) -> tuple[str, int | None] | None:
        """Why the project has no newer overview now, and in how many seconds it may have one."""
        held = self._overviews.held(project)
        return None if held is None else self._told(held)

    # ---- what ends the work, and what takes summaries away ----

    def on_session(self, indexed: IndexedSession) -> None:
        """The hub's hook: a session changed. Memory only."""
        entry = self._book.get(indexed.session_id)
        if entry is None:
            return
        if not self._book.in_picture(indexed.summary):
            self._forget(indexed.session_id)
        elif is_unheld(indexed.summary):
            self._let_go(entry)
        elif entry.leaving is not None:
            entry.leaving.cancel()
            entry.leaving = None

    def on_session_dropped(self, session_id: str) -> None:
        """The hub's hook: a session left the gateway. Memory only."""
        self._forget(session_id)

    def end_account(self, username: str) -> None:
        """End what is under way for an account that was disabled, and begin nothing more for the
        calls there are. Nothing that is kept goes, so a call goes on from there once the account
        is enabled again."""
        self._ends[username] += 1
        self._overviews.end_account(username)
        self._runs.end_account(username)
        self._refresher.end_account(username)

    async def forget_account(self, username: str) -> None:
        """A deleted account takes every summary with it."""
        self.end_account(username)
        self._overviews.forget_account(username)
        for entry in self._book:
            if entry.username == username:
                self._book.drop(entry.session_id)
        self._calls.forget(username)
        self._refresher.forget_account(username)
        await self._store.forget_account(username)

    async def forget_device(self, device_id: str) -> None:
        """A removed computer takes the summaries of its sessions with it."""
        for entry in self._book:
            if entry.device_id == device_id:
                self._forget(entry.session_id)
        self._refresher.forget_device(device_id)
        await self._store.forget_device(device_id)

    def _forget(self, session_id: str) -> None:
        """Take a session out: its work, its summary and every overview that holds some of it."""
        entry = self._book.drop(session_id)
        if entry is not None:
            self._overviews.forget_session(entry.username, session_id)
            self._store.discard(session_id)

    def _let_go(self, entry: Tracked) -> None:
        """Nothing holds the session: its summary goes in a while, unless something does again."""
        if entry.leaving is None:
            entry.leaving = asyncio.create_task(self._leave(entry.session_id))

    async def _leave(self, session_id: str) -> None:
        await self._around.sleep(LET_GO_SECONDS)
        self._forget(session_id)
