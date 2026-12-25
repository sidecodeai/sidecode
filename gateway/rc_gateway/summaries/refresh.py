"""Bringing one session's summary up to date (A74).

A refresh starts when a call finds that the session went on since its history was last read to the
end. It reads on from the cursor, hands each part to the model with the summary so far, and keeps
the new summary with its cursor before it reads the next part: one that stops half-way, for the
account's hour or allowance, its own time, a failure or a restart, is gone on with from there. A
part that says nothing moves the cursor without a call. The refresh is the session's, not a call's:
calls wait for it and none of them ends it.

Whose model it is, the account's policy says once, before the first page is read. Its refusal, like
the model's own over the account's allowance, ends the refresh and is no failure.

Each refresh writes one log line, ``session summary``, with ids and counts and never anything a
person or an agent wrote, nor the model's answer.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import partial

from ..board.history import read_page
from ..board.llm import BoardModel, Completion, ModelFailure
from ..board.pacing import backoff_until
from ..board.policy import BoardRefusal
from ..logging import logger
from .around import Around
from .book import Book, Refresh, Tracked
from .calls import ModelCalls, NotNow
from .limits import (
    BACKOFF_SECONDS,
    CONCURRENT_REFRESHES,
    HISTORY_PAGE_BYTES,
    HISTORY_PAGE_EVENTS,
    HISTORY_PAGE_SECONDS,
    HISTORY_SMALL_PAGE_EVENTS,
    INTERVAL_WAIT_SECONDS,
    LAST_CHUNK_SECONDS,
    REFRESHES_PER_ACCOUNT,
    SESSION_INTERVAL_SECONDS,
)
from .prompt import read_summary, summary_messages
from .reader import Page, Part, Reader
from .status import (
    COMPUTER_OFFLINE,
    CUT_OFF,
    HISTORY_UNAVAILABLE,
    HOURLY_LIMIT,
    MODEL_FAILED,
    NOT_NOW,
    REFRESHED_RECENTLY,
    STOPPED,
    Held,
)
from .store import SummaryRow

log = logger("rc_gateway.summaries")

#: How a refresh ended, for its log line, beside what ``status.py`` names.
DONE = "done"
GONE = "gone"


@dataclass
class _Record:
    """What one refresh's log line says."""

    entry: Tracked
    started: float = field(default_factory=time.monotonic)
    outcome: str = STOPPED
    parts: int = 0
    chars: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def asked(self, part: Part, completion: Completion) -> None:
        self.parts += 1
        self.chars += len(part.text)
        self.input_tokens += completion.input_tokens or 0
        self.output_tokens += completion.output_tokens or 0

    def write(self) -> None:
        log.info(
            "session summary",
            session_id=self.entry.session_id,
            device_id=self.entry.device_id,
            username=self.entry.username,
            outcome=self.outcome,
            parts=self.parts,
            chars=self.chars,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            ms=int((time.monotonic() - self.started) * 1000),
        )


class Refresher:
    def __init__(
        self, around: Around, book: Book, calls: ModelCalls, *, forget: Callable[[str], None]
    ) -> None:
        self._around = around
        self._book = book
        self._calls = calls
        #: Takes a session that turned out to have left out of everything.
        self._forget = forget
        self._turns = asyncio.Semaphore(CONCURRENT_REFRESHES)
        self._account_turns: dict[str, asyncio.Semaphore] = {}
        self._device_locks: dict[str, asyncio.Lock] = {}

    def end_account(self, username: str) -> None:
        """End the account's refreshes, those that wait for their turn included. What they kept
        stays, and the next ones go on from there."""
        for entry in self._book:
            if entry.username == username and entry.refresh is not None:
                entry.refresh.end()

    def forget_account(self, username: str) -> None:
        self._account_turns.pop(username, None)

    def forget_device(self, device_id: str) -> None:
        self._device_locks.pop(device_id, None)

    def held(self, entry: Tracked) -> Held | None:
        """What keeps the session from being refreshed now, or ``None``."""
        now, row, last = self._around.now_ms(), entry.row, entry.refresh
        refused = self._calls.refused(entry.username)
        if refused is not None:
            return Held(refused)
        if not self._around.host.device_online(entry.device_id):
            return Held(COMPUTER_OFFLINE)
        if row.retry_at is not None and row.retry_at > now:
            return Held(entry.failed, row.retry_at)
        hour_over = self._calls.retry_at(entry.username)
        if hour_over is not None:
            return Held(HOURLY_LIMIT, hour_over)
        begins = _next_start(last)
        if begins - now > INTERVAL_WAIT_SECONDS * 1000:
            return Held(REFRESHED_RECENTLY, begins)
        return None

    def start(self, entry: Tracked) -> Refresh:
        """Refresh the session: now, or once what is left of the interval has passed."""
        now = self._around.now_ms()
        refresh = Refresh(max(now, _next_start(entry.refresh)))
        entry.refresh = refresh
        wait = (refresh.started_at - now) / 1000
        refresh.task = asyncio.create_task(self._run(entry, refresh, wait))
        return refresh

    async def _run(self, entry: Tracked, refresh: Refresh, wait: float) -> None:
        if wait > 0:
            await self._around.sleep(wait)
        # The account's turn first: a session that waits for it takes no place of the gateway's.
        account = self._account_turns.setdefault(
            entry.username, asyncio.Semaphore(REFRESHES_PER_ACCOUNT)
        )
        async with account, self._turns:
            await self._take_turn(entry, refresh)

    async def _take_turn(self, entry: Tracked, refresh: Refresh) -> None:
        record = _Record(entry)
        try:
            record.outcome = await self._read_through(entry, refresh, record)
        except Exception:
            log.exception("session summary failed", session_id=entry.session_id)
            record.outcome = MODEL_FAILED
            with contextlib.suppress(Exception):
                await self._failed(entry, MODEL_FAILED)
        finally:
            record.write()

    async def _read_through(self, entry: Tracked, refresh: Refresh, record: _Record) -> str:
        """Read what is new of the session on the model its account is given; how it ended.

        The time it has counts from when it was asked for, so one whose turn came too late reads
        nothing and has not failed.
        """
        if not await self._still_there(entry):
            self._forget(entry.session_id)
            return GONE
        until = refresh.started_at + LAST_CHUNK_SECONDS * 1000
        if self._around.now_ms() > until:
            return NOT_NOW
        try:
            model = await self._calls.admit(entry.username)
            return await self._read_on(entry, refresh, record, model, until)
        except NotNow:
            return NOT_NOW
        except BoardRefusal as refusal:
            return refusal.reason
        except ModelFailure as failure:
            return await self._model_failed(entry, failure.cut_off)

    async def _read_on(
        self, entry: Tracked, refresh: Refresh, record: _Record, model: BoardModel, until: int
    ) -> str:
        """Read from the cursor to the end of the history, part by part; how it ended."""
        row = entry.row
        reader = Reader(partial(self._page, entry), row.through_seq)
        while self._around.now_ms() <= until:
            part = await reader.part()
            if part is None:
                return await self._unread(entry)
            if part.text:
                completion = await self._calls.on_conversation(
                    entry.username, model, summary_messages(row.summary, part.text), until=until
                )
                record.asked(part, completion)
                summary = read_summary(completion.text)
                if summary is None:
                    return await self._model_failed(entry, completion.cut_off)
                row = replace(row, summary=summary, updated_at=self._around.now_ms())
            row = _moved(row, part)
            if not await self._book.keep(entry, row):
                return GONE
            if part.checked_seq is not None:
                refresh.reached_end = True
                return DONE
        return NOT_NOW

    async def _still_there(self, entry: Tracked) -> bool:
        """False when the session left before its refresh was under way: it is gone, closed or
        somebody else's, or nothing holds it and nothing is kept of it."""
        account = await self._around.host.session_account(entry.session_id)
        indexed = await self._around.sessions.get(entry.session_id)
        if indexed is None or account != (entry.device_id, entry.username):
            return False
        return self._book.in_picture(indexed.summary)

    async def _page(self, entry: Tracked, after_seq: int) -> Page | None:
        """The next page of the history, one read per computer at a time.

        A whole page that cannot be had is asked for once more as a small one, which is never
        over the size one reply may have.
        """
        lock = self._device_locks.setdefault(entry.device_id, asyncio.Lock())
        for events in (HISTORY_PAGE_EVENTS, HISTORY_SMALL_PAGE_EVENTS):
            async with lock:
                # Before the page: whatever the session says while it is read counts as new.
                indexed = await self._around.sessions.get(entry.session_id)
                page = await read_page(
                    self._around.host.ask_device,
                    entry.device_id,
                    entry.session_id,
                    {"after_seq": after_seq},
                    limit=events,
                    seconds=HISTORY_PAGE_SECONDS,
                    max_bytes=HISTORY_PAGE_BYTES,
                )
            if indexed is None:
                return None
            if page is not None:
                return Page(*page, indexed.last_seq)
            if not self._around.host.device_online(entry.device_id):
                return None
        return None

    async def _unread(self, entry: Tracked) -> str:
        """A page could not be had: the computer went away, which costs nothing, or it failed."""
        if not self._around.host.device_online(entry.device_id):
            return COMPUTER_OFFLINE
        return await self._failed(entry, HISTORY_UNAVAILABLE)

    async def _model_failed(self, entry: Tracked, cut_off: bool) -> str:
        """The log says when it was an answer that was cut off, which is the operator's to mend."""
        reason = await self._failed(entry, MODEL_FAILED)
        return CUT_OFF if cut_off else reason

    async def _failed(self, entry: Tracked, reason: str) -> str:
        """The summary stays as far as it got, and the next try waits a back-off."""
        failures = entry.row.failures + 1
        retry_at = backoff_until(failures, self._around.now_ms(), BACKOFF_SECONDS)
        entry.failed = reason
        row = replace(entry.row, failures=failures, retry_at=retry_at)
        await self._book.keep(entry, row)
        return reason


def _moved(row: SummaryRow, part: Part) -> SummaryRow:
    """``row`` with the cursors of a part that was dealt with, and no failure behind it."""
    checked = row.checked_seq if part.checked_seq is None else part.checked_seq
    return replace(
        row, through_seq=part.through_seq, checked_seq=checked, failures=0, retry_at=None
    )


def _next_start(last: Refresh | None) -> int:
    """The earliest a session's next refresh may start, ms."""
    if last is None or not last.reached_end:
        return 0
    return last.started_at + SESSION_INTERVAL_SECONDS * 1000
