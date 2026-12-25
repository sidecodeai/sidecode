"""A project's overview: one model call over its sessions' summaries (A74).

An overview is kept in memory only, with what it was made of, and stands for as long as that is the
same: the summaries, the titles and the states of the sessions. A project with one summarized
session needs no call, since the session's own summary says where the project stands. Projects that
hold the same sessions share one, there already or being written. When a session leaves, every
overview that holds something of it goes at once, and one being written is begun again without it. A
model that fails is asked less and less often, for each project on its own; an account whose policy
refuses it has not failed.

Each call writes one log line, ``project overview``, with counts and never the folder, a title or
the model's answer.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..board.llm import ModelFailure
from ..board.pacing import backoff_until
from ..board.policy import REASONS, BoardRefusal
from ..logging import logger
from .around import Around
from .book import Book
from .calls import ModelCalls, NotNow
from .folders import Project
from .limits import (
    BACKOFF_SECONDS,
    INTERVAL_WAIT_SECONDS,
    OVERVIEW_SECONDS,
    OVERVIEW_TURN_SECONDS,
    OVERVIEWS_PER_ACCOUNT,
    PROJECT_INTERVAL_SECONDS,
)
from .prompt import overview_messages, read_overview, sessions_text
from .status import (
    CUT_OFF,
    HOURLY_LIMIT,
    MODEL_FAILED,
    NOT_NOW,
    REFRESHED_RECENTLY,
    STOPPED,
    Held,
)
from .summary import Overview, Source, Summary, overview_of

log = logger("rc_gateway.summaries")

WORKING = "working"
IDLE = "idle"
#: A session's state in the words the model is told; every other one is at rest.
STATES = {
    "starting": WORKING,
    "running": WORKING,
    "needs_approval": "waiting for an approval",
    "needs_input": "waiting for an answer",
    "error": "stopped by an error",
}

#: How a call ended, for its log line, beside what ``status.py`` names.
WRITTEN = "written"
INVALID_OUTPUT = "invalid_output"


@dataclass(frozen=True)
class Kept:
    overview: Overview
    #: The summaries it was made of, by session.
    summaries: Mapping[str, Summary]
    #: A fingerprint of those, and of the sessions' titles and states.
    made_of: str
    made_at: int

    @property
    def session_ids(self) -> frozenset[str]:
        return frozenset(self.summaries)

    @property
    def of_several(self) -> bool:
        """Whether the model wrote it. A single session's own summary only stands in for one."""
        return len(self.summaries) > 1

    def holds(self, summaries: Mapping[str, Summary]) -> bool:
        """Whether it was made of every one of ``summaries``, as each of them is."""
        return all(self.summaries.get(name) == summary for name, summary in summaries.items())


@dataclass(frozen=True)
class _Answer:
    """What a call came to: the overview, or how it ended without one."""

    outcome: str
    overview: Overview | None = None


@dataclass(eq=False)
class _Call:
    """The model writing an overview, and whose summaries it was given."""

    username: str
    session_ids: frozenset[str]
    #: What the overview will be made of, as ``Kept`` has it.
    made_of: str
    task: asyncio.Task[_Answer]
    #: One of the sessions left, so whatever comes back is not to be kept.
    void: bool = False
    #: Set when nothing more comes of it: its overview is kept by then, if there is one.
    over: asyncio.Event = field(default_factory=asyncio.Event)

    def drop(self) -> None:
        self.void = True
        self.task.cancel()


@dataclass(eq=False)
class _Shelf:
    """One project's place: its overview, and what the next one waits for."""

    kept: Kept | None = None
    #: When the last one that counts was begun, ms.
    begun_at: int | None = None
    #: How many failed in a row, and until when the model is not asked for another, ms.
    failures: int = 0
    retry_at: int | None = None


class Overviews:
    def __init__(self, around: Around, book: Book, calls: ModelCalls) -> None:
        self._around = around
        self._book = book
        self._calls = calls
        #: By account, the projects with the most recently used last.
        self._shelves: dict[str, OrderedDict[Project, _Shelf]] = {}
        #: Apart from the shelves, one of which may be given up while its overview is written.
        self._under_way: set[_Call] = set()

    def get(self, project: Project) -> Kept | None:
        return self._shelf(project).kept

    def _shelf(self, project: Project) -> _Shelf:
        shelves = self._shelves.setdefault(project.username, OrderedDict())
        shelf = shelves.setdefault(project, _Shelf())
        shelves.move_to_end(project)
        while len(shelves) > OVERVIEWS_PER_ACCOUNT:
            shelves.popitem(last=False)
        return shelf

    # ---- what an overview is made of ----

    def sources(self, username: str, sessions: Iterable[Mapping[str, Any]]) -> list[Source]:
        """The sessions with a summary, oldest first: an order their activity does not change."""
        found: list[tuple[int, Source]] = []
        for session in sessions:
            entry = self._book.entry_of(session)
            if entry is None or entry.username != username or not self._book.in_picture(session):
                continue
            if entry.row.summary is None:
                continue
            source = Source(
                session_id=entry.session_id,
                title=str(session.get("title") or ""),
                state=STATES.get(str(session.get("state")), IDLE),
                summary=entry.row.summary,
                whole=entry.row.checked_seq > 0,
                made_at=entry.row.updated_at,
                said_at=_moment(session, "updated_at"),
            )
            found.append((_moment(session, "created_at"), source))
        found.sort(key=lambda item: (item[0], item[1].session_id))
        return [source for _, source in found]

    def settle(self, project: Project, sources: Sequence[Source]) -> bool:
        """Whether the project's overview says what ``sources`` do, made here if that takes no
        model: none of nothing, what another folder with the same sessions has, and a single
        session's own summary."""
        shelf = self._shelf(project)
        if not sources:
            shelf.kept = None
            return True
        same = self._made_of(project.username, _fingerprint(sources))
        if same is not None:
            shelf.kept = same
            return True
        if len(sources) == 1:
            self._keep(project, sources, overview_of(sources[0]), sources[0].made_at)
            return True
        return False

    def _made_of(self, username: str, made_of: str) -> Kept | None:
        every = (shelf.kept for shelf in self._shelves.get(username, {}).values())
        return next((kept for kept in every if kept is not None and kept.made_of == made_of), None)

    def _keep(
        self, project: Project, sources: Sequence[Source], overview: Overview, made_at: int
    ) -> None:
        self._shelf(project).kept = Kept(
            overview=overview,
            summaries={source.session_id: source.summary for source in sources},
            made_of=_fingerprint(sources),
            made_at=made_at,
        )

    # ---- writing one ----

    def held(self, project: Project) -> Held | None:
        """What keeps the project from a new overview now, or ``None``."""
        now, shelf = self._around.now_ms(), self._shelf(project)
        refused = self._calls.refused(project.username)
        if refused is not None:
            return Held(refused)
        if shelf.retry_at is not None and shelf.retry_at > now:
            return Held(MODEL_FAILED, shelf.retry_at)
        hour_over = self._calls.retry_at(project.username)
        if hour_over is not None:
            return Held(HOURLY_LIMIT, hour_over)
        opens = _next_start(shelf)
        return Held(REFRESHED_RECENTLY, opens) if opens > now else None

    def may_begin(self, project: Project, patience: int) -> bool:
        """Whether a new overview may be begun: now, or after what is left of the interval when a
        call that has to answer at ``patience`` (ms) can still see it then."""
        held = self.held(project)
        if held is None:
            return True
        if held.reason != REFRESHED_RECENTLY or held.until is None:
            return False
        latest = patience - OVERVIEW_SECONDS * 1000
        return held.until <= max(latest, self._around.now_ms() + INTERVAL_WAIT_SECONDS * 1000)

    async def write(self, project: Project, session_ids: Sequence[str], patience: int) -> None:
        """Make the project's overview say what its sessions' summaries say now.

        The one there is stays when that cannot be done now: too soon after the last one for a call
        that has to answer at ``patience`` (ms), over the account's hour, or the model failed.
        """
        if self.settle(project, await self._read_sources(project.username, session_ids)):
            return
        if not self.may_begin(project, patience):
            return
        wait = _next_start(self._shelf(project)) - self._around.now_ms()
        if wait > 0:
            await self._around.sleep(wait / 1000)
        await self._write_now(project, session_ids, interim=False)

    async def write_interim(self, project: Project, session_ids: Sequence[str]) -> None:
        """An overview of the summaries there are, for a call that cannot wait for the rest. The
        interval does not count for it, nor after it; the other limits do."""
        held = self.held(project)
        if held is None or held.reason == REFRESHED_RECENTLY:
            await self._write_now(project, session_ids, interim=True)

    async def _write_now(
        self, project: Project, session_ids: Sequence[str], *, interim: bool
    ) -> None:
        """Ask the model, and once more whenever a session leaves meanwhile, for as long as an
        overview may wait for its turn. One that another project is having written of the same is
        waited for instead, and the model is asked here only when nothing came of it."""
        until = self._around.now_ms() + OVERVIEW_TURN_SECONDS * 1000
        again = True
        while again:
            sources = await self._read_sources(project.username, session_ids)
            if self.settle(project, sources):
                return
            same = self._being_written(project.username, _fingerprint(sources))
            if same is None:
                again = await self._attempt(project, sources, until, interim)
            else:
                await same.over.wait()

    def _being_written(self, username: str, made_of: str) -> _Call | None:
        """The call that writes an overview of just that, whichever project it is for."""
        for call in self._under_way:
            if call.username == username and call.made_of == made_of and not call.void:
                return call
        return None

    async def _read_sources(self, username: str, session_ids: Sequence[str]) -> list[Source]:
        found = [await self._around.sessions.get(session_id) for session_id in session_ids]
        return self.sources(username, [item.summary for item in found if item is not None])

    async def _attempt(
        self, project: Project, sources: Sequence[Source], until: int, interim: bool
    ) -> bool:
        """Have the model write the overview and keep what it gives. True when a session it was
        given left meanwhile, so that it has to be begun again."""
        task = asyncio.create_task(self._ask(project, sources, until, interim))
        given = frozenset(source.session_id for source in sources)
        call = _Call(project.username, given, _fingerprint(sources), task)
        self._under_way.add(call)
        try:
            await asyncio.wait({task})
            if not call.void and not task.cancelled():
                self._note(project, sources, task.result())
        finally:
            self._under_way.discard(call)
            task.cancel()
            call.over.set()
        return call.void

    def _note(self, project: Project, sources: Sequence[Source], answer: _Answer) -> None:
        """Keep the overview that came of a call, or count the failure."""
        shelf, now = self._shelf(project), self._around.now_ms()
        if answer.overview is not None:
            shelf.failures, shelf.retry_at = 0, None
            self._keep(project, sources, answer.overview, now)
        elif answer.outcome != NOT_NOW and answer.outcome not in REASONS:
            shelf.failures += 1
            shelf.retry_at = backoff_until(shelf.failures, now, BACKOFF_SECONDS)

    async def _ask(
        self, project: Project, sources: Sequence[Source], until: int, interim: bool
    ) -> _Answer:
        username, started = project.username, time.monotonic()
        fields: dict[str, Any] = {"username": username, "sessions": len(sources)}
        outcome, overview = STOPPED, None

        def begun() -> None:
            if not interim:
                self._shelf(project).begun_at = self._around.now_ms()

        try:
            model = await self._calls.admit(username)
            answer = await self._calls.on_overview(
                username, model, overview_messages(sources), until=until, begun=begun
            )
            fields["input_tokens"] = answer.input_tokens
            fields["output_tokens"] = answer.output_tokens
            overview = read_overview(answer.text, sources)
            if overview is not None:
                outcome = WRITTEN
            else:
                outcome = CUT_OFF if answer.cut_off else INVALID_OUTPUT
        except NotNow:
            outcome = NOT_NOW
        except BoardRefusal as refusal:
            outcome = refusal.reason
        except ModelFailure as failure:
            outcome = CUT_OFF if failure.cut_off else MODEL_FAILED
        except Exception:
            log.exception("project overview failed", username=username)
            outcome = MODEL_FAILED
        finally:
            took = int((time.monotonic() - started) * 1000)
            log.info("project overview", **fields, interim=interim, outcome=outcome, ms=took)
        return _Answer(outcome, overview)

    # ---- what ends a call, and what takes an overview away ----

    def end_account(self, username: str) -> None:
        """End the account's calls. Whoever has one made would do it too, but a moment later, in
        which the model could still be asked."""
        for call in self._under_way:
            if call.username == username:
                call.task.cancel()

    def end_all(self) -> list[asyncio.Task[_Answer]]:
        """End every call, whoever has it made, and return the tasks to wait for."""
        tasks = [call.task for call in self._under_way]
        for task in tasks:
            task.cancel()
        return tasks

    def forget_session(self, username: str, session_id: str) -> None:
        """A session left: so does every overview that holds something of it."""
        for shelf in self._shelves.get(username, {}).values():
            if shelf.kept is not None and session_id in shelf.kept.session_ids:
                shelf.kept = None
        for call in self._under_way:
            if session_id in call.session_ids:
                call.drop()

    def forget_account(self, username: str) -> None:
        self._shelves.pop(username, None)
        for call in self._under_way:
            if call.username == username:
                call.drop()


def _next_start(shelf: _Shelf) -> int:
    """The earliest a project's next overview may be begun, ms."""
    return 0 if shelf.begun_at is None else shelf.begun_at + PROJECT_INTERVAL_SECONDS * 1000


def _fingerprint(sources: Sequence[Source]) -> str:
    text = "\n".join([*(source.session_id for source in sources), sessions_text(sources)])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _moment(session: Mapping[str, Any], name: str) -> int:
    at = session.get(name)
    return at if isinstance(at, int) and not isinstance(at, bool) else 0
