"""One project's work: refresh its sessions, then write its overview (A74).

There is one piece of work for a project at a time. A call joins it or, when there is something to
do, starts it, and nothing but a call ever starts any. It waits for the refreshes it finds under
way when it begins, for `READING_SECONDS` at most, and writes the overview of the summaries there
are then. So neither sessions that never rest nor one that takes long to read keep a project from
its overview: what a call brings later is the next piece of work's, and a session that is still
being read goes on by itself. The refreshes are the sessions' own, so a folder and the folder above
it wait for the same ones.
"""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..logging import logger
from .around import Around
from .book import Book, Refresh
from .folders import Project
from .limits import OVERVIEW_SECONDS, READING_SECONDS
from .overview import Overviews
from .refresh import Refresher

log = logger("rc_gateway.summaries")

Session = Mapping[str, Any]


@dataclass(eq=False)
class Run:
    project: Project
    #: The refreshes that were under way when it began, all it ever waits for.
    refreshes: tuple[Refresh, ...]
    started_at: int
    #: The sessions its calls looked at, whose summaries the overview is made of.
    session_ids: tuple[str, ...] = ()
    #: When the last of the calls that joined has to answer, ms.
    patience: int = 0
    #: It still waits for refreshes. After that the overview comes at once, and no interim one.
    reading: bool = True
    task: asyncio.Task[None] | None = None
    interim: asyncio.Task[None] | None = None

    @property
    def finished(self) -> bool:
        return self.task is not None and self.task.done()

    @property
    def ended(self) -> bool:
        """Whether it was ended before it was done, as its account or the gateway was."""
        return self.task is not None and self.task.cancelled()

    def tasks(self) -> list[asyncio.Task[None]]:
        return [task for task in (self.task, self.interim) if task is not None]


class Runs:
    def __init__(
        self, around: Around, book: Book, refresher: Refresher, overviews: Overviews
    ) -> None:
        self._around = around
        self._book = book
        self._refresher = refresher
        self._overviews = overviews
        self._runs: dict[Project, Run] = {}

    # ---- a call ----

    def join(self, project: Project, sessions: Sequence[Session], until: int) -> Run | None:
        """The project's work, begun if there is any, for a call that found ``sessions`` and has to
        answer at ``until`` (ms); ``None`` when there is nothing in it that the call lacks and
        could still get.
        """
        refreshes, lacking = self._refreshes(project.username, sessions)
        if not lacking and self.settled(project, sessions):
            return None
        run = self._runs.get(project)
        if run is None:
            if not lacking and not self._overviews.may_begin(project, until):
                return None
            run = self._runs[project] = Run(project, refreshes, self._around.now_ms())
            run.task = asyncio.create_task(self._work(run))
        ids = (str(session["session_id"]) for session in sessions)
        run.session_ids = tuple(dict.fromkeys((*run.session_ids, *ids)))
        run.patience = max(run.patience, until)
        return run

    def _refreshes(
        self, username: str, sessions: Sequence[Session]
    ) -> tuple[tuple[Refresh, ...], bool]:
        """The refreshes under way for the sessions, those that are due and may be started now,
        and whether any of them is to bring something the call found."""
        under_way, lacking = [], False
        for session in sessions:
            entry = self._book.track(
                str(session["session_id"]), username, str(session["device_id"])
            )
            due = entry.row.is_due(last_seq(session))
            if due and not entry.refreshing and self._refresher.held(entry) is None:
                self._refresher.start(entry)
            if entry.refresh is not None and entry.refresh.running:
                under_way.append(entry.refresh)
                lacking = lacking or due
        return tuple(under_way), lacking

    def settled(self, project: Project, sessions: Sequence[Session]) -> bool:
        """Whether the project's overview says what the sessions' summaries say now."""
        return self._overviews.settle(project, self._overviews.sources(project.username, sessions))

    async def wait(self, run: Run, until: int) -> None:
        """Wait for the work, until ``until`` (ms) at most; it goes on after that.

        A project without an overview gets an interim one, of the summaries there are, when its
        sessions are not done in time for the real one.
        """
        if run.task is None:
            return
        if not await self._ended([run.task], until - OVERVIEW_SECONDS * 1000):
            self._begin_interim(run)
            await self._ended([run.task], until)

    def _begin_interim(self, run: Run) -> None:
        if not run.reading or run.interim is not None:
            return
        kept = self._overviews.get(run.project)
        if kept is not None and kept.of_several:
            return
        entries = [self._book.get(session_id) for session_id in run.session_ids]
        if sum(entry is not None and entry.row.summary is not None for entry in entries) < 2:
            return
        run.interim = asyncio.create_task(
            self._overviews.write_interim(run.project, run.session_ids)
        )

    # ---- the work ----

    async def _work(self, run: Run) -> None:
        try:
            reading = [refresh.task for refresh in run.refreshes if refresh.task is not None]
            await self._ended(reading, run.started_at + READING_SECONDS * 1000)
            run.reading = False
            if run.interim is not None:
                await asyncio.wait({run.interim})
            await self._overviews.write(run.project, run.session_ids, run.patience)
        except Exception:
            log.exception("project summary failed", username=run.project.username)
        finally:
            if self._runs.get(run.project) is run:
                del self._runs[run.project]

    async def _ended(self, tasks: Collection[asyncio.Task[None]], at: int) -> bool:
        """Whether all of ``tasks`` ended, waited for until ``at`` (ms). None is ended here."""
        left = at - self._around.now_ms()
        waiting = {task for task in tasks if not task.done()}
        if left > 0 and waiting:
            timer = asyncio.ensure_future(self._around.sleep(left / 1000))
            try:
                while waiting and not timer.done():
                    await asyncio.wait({*waiting, timer}, return_when=asyncio.FIRST_COMPLETED)
                    waiting = {task for task in waiting if not task.done()}
            finally:
                timer.cancel()
        return not waiting

    # ---- what ends it ----

    def end_account(self, username: str) -> None:
        for project, run in list(self._runs.items()):
            if project.username == username:
                del self._runs[project]
                for task in run.tasks():
                    task.cancel()

    def end_all(self) -> list[asyncio.Task[None]]:
        """End every piece of work, and return the tasks to wait for."""
        runs, self._runs = list(self._runs.values()), {}
        tasks = [task for run in runs for task in run.tasks()]
        for task in tasks:
            task.cancel()
        return tasks


def last_seq(session: Session) -> int:
    value = session.get("last_seq")
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
