"""Codex's sessions as the shared daemon lists them (A81).

The daemon reads its own index, and a thread's items from wherever Codex keeps them: nothing is
loaded, resumed or told to anybody else. It lists the archived threads apart from the others, and a
session closed from an app is one of those, so a page is put together from two lists. Where each
stood is the daemon's cursor of the page being read and how many of its rows are behind us.
"""

from __future__ import annotations

import time
from typing import Any

from ....errors import RcError
from ....logging_setup import logger
from ...base import Emit
from ...odd_rows import spared
from ...past import (
    PAGE_TIME,
    OpenedSession,
    PastPage,
    PastQuery,
    PastSession,
    bad_cursor,
    first_words,
    moment,
    title_line,
)
from ...past_rows import HistoryRows
from .. import item_mark
from ..errors import CodexError
from ..messages import plain_message
from ..translate import CodexTranslator
from . import threads
from .items import items_of, written_at
from .rpc import DaemonClient

log = logger("rc_client.codex.daemon.past")

# One page of the daemon's own, which it answers as fast as a shorter one.
ROWS = 100
LIST_TIMEOUT = 10.0
# How much of a thread an opened session gets.
MAX_ITEMS = 400
LISTS = {"listed": False, "archived": True}


def is_position(after: Any) -> bool:
    """Whether a page ended in the daemon's lists rather than among the files on disk."""
    return isinstance(after, dict)


async def page(client: DaemonClient, query: PastQuery) -> PastPage:
    after = query.after if query.after is not None else {name: [None, 0] for name in LISTS}
    lists = [ThreadList(client, name, after) for name in LISTS]
    until = time.monotonic() + PAGE_TIME
    found: dict[str, PastSession] = {}
    while len(found) < query.limit:
        rows = [(row, each) for each in lists if (row := await each.row()) is not None]
        if not rows:
            break
        row, newest = max(rows, key=lambda pair: _used_at(pair[0]))
        newest.step()
        past = _past(row)
        taken = query.pick(past) if past is not None else None
        if taken is not None:
            found.setdefault(taken.session_id, taken)
        if time.monotonic() >= until:
            break
    left = {each.name: each.position for each in lists}
    more = any(position is not None for position in left.values())
    return PastPage(list(found.values()), left if more else None)


class ThreadList:
    """One of the daemon's two lists, a row at a time, the most recently used thread first."""

    def __init__(self, client: DaemonClient, name: str, after: dict[str, Any]) -> None:
        self.name = name
        self._client = client
        self._cursor: str | None = None
        self._behind = 0
        self._rows: list[dict[str, Any]] | None = None
        self._following: str | None = None
        self._over = after.get(name) is None
        if not self._over:
            self._cursor, self._behind = _place(after[name])

    @property
    def position(self) -> list[Any] | None:
        """Where a later page goes on; None at the end of the list."""
        if self._over:
            return None
        if self._rows is None or self._behind < len(self._rows):
            return [self._cursor, self._behind]
        return [self._following, 0] if self._following is not None else None

    async def row(self) -> dict[str, Any] | None:
        while not self._over:
            if self._rows is None:
                await self._read()
            rows = self._rows or []
            if self._behind < len(rows):
                return rows[self._behind]
            if self._following is None or not rows:
                self._over = True
                break
            self._cursor, self._behind, self._rows = self._following, 0, None
        return None

    def step(self) -> None:
        self._behind += 1

    async def _read(self) -> None:
        params: dict[str, Any] = {
            "limit": ROWS,
            "sortKey": "updated_at",
            "sortDirection": "desc",
            "archived": LISTS[self.name],
        }
        if self._cursor is not None:
            params["cursor"] = self._cursor
        answer = await self._answer(params)
        data = answer.get("data")
        self._rows = (
            [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []
        )
        following = answer.get("nextCursor")
        self._following = following if isinstance(following, str) and following else None

    async def _answer(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            return await _ask(self._client, "thread/list", params)
        except CodexError as exc:
            if not LISTS[self.name]:
                raise
            # The sessions nobody put away are worth having without the others.
            log.info("codex does not list its archived threads", error=exc.message[:120])
            return {}


def _place(position: Any) -> tuple[str | None, int]:
    if isinstance(position, list) and len(position) == 2:
        cursor, behind = position
        if (cursor is None or isinstance(cursor, str)) and isinstance(behind, int) and behind >= 0:
            return cursor, behind
    raise bad_cursor()


def _used_at(row: dict[str, Any]) -> int:
    return moment(row.get("updatedAt")) or 0


def _past(row: dict[str, Any]) -> PastSession | None:
    """A row as a past session: None for another application's thread and for an empty one."""
    summary = next(iter(threads.summaries([row])), None)
    if summary is None or threads.is_empty(summary):
        return None
    name = title_line(str(row.get("name") or ""))
    return PastSession(
        session_id=summary.thread_id,
        cwd=summary.cwd,
        title=name or first_words(str(row.get("preview") or "")),
        updated_at=summary.updated_at,
        created_at=summary.created_at,
        named=bool(name),
    )


async def open_session(client: DaemonClient, thread_id: str) -> OpenedSession | None:
    try:
        answer = await _ask(client, "thread/read", {"threadId": thread_id})
    except CodexError:
        # It has no such thread.
        return None
    thread = answer.get("thread")
    row = thread if isinstance(thread, dict) else answer
    past, summary = _past(row), threads.ThreadSummary.parse(row)
    if past is None or summary is None:
        return None
    rows = HistoryRows(past.created_at or past.updated_at)
    translator = CodexTranslator(past.cwd)

    def said(entry: dict[str, Any]) -> list[Emit]:
        return translator.item(entry["item"], True, written_at(entry))

    entries = await _entries(client, thread_id)
    for entry in entries:
        rows.add(map(plain_message, spared(said, entry)), written_at(entry))
    settings = {"model": summary.model, "effort": summary.effort}
    return OpenedSession(
        past,
        events=rows.events(),
        settings={key: value for key, value in settings.items() if value},
        last_item=item_mark.last_finished(entry["item"] for entry in entries),
    )


async def _entries(client: DaemonClient, thread_id: str) -> list[dict[str, Any]]:
    """The last items of a thread, oldest first.

    A daemon that will not page through a thread that is not loaded gives it whole. One that
    refuses that too leaves the history to the first message, which resumes the thread.
    """
    try:
        return await _last_items(client, thread_id)
    except CodexError as exc:
        log.info("codex does not page through this thread", error=exc.message[:120])
    try:
        answer = await _ask(client, "thread/read", {"threadId": thread_id, "includeTurns": True})
    except CodexError as exc:
        log.warning("the history of a codex thread could not be read", error=exc.message[:120])
        return []
    thread = answer.get("thread")
    turns = thread.get("turns") if isinstance(thread, dict) else None
    entries = [
        {"turnId": turn.get("id"), "item": item}
        for turn in (turns if isinstance(turns, list) else [])
        if isinstance(turn, dict)
        for item in turn.get("items") or []
        if isinstance(item, dict)
    ]
    return entries[-MAX_ITEMS:]


async def _last_items(client: DaemonClient, thread_id: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    cursor: str | None = None
    while len(found) < MAX_ITEMS:
        params: dict[str, Any] = {"threadId": thread_id, "limit": ROWS, "sortDirection": "desc"}
        if cursor is not None:
            params["cursor"] = cursor
        answer = await _ask(client, "thread/items/list", params)
        entries = items_of(answer)
        found.extend(entries)
        following = answer.get("nextCursor")
        if not entries or not isinstance(following, str) or not following:
            break
        cursor = following
    return found[::-1]


async def _ask(client: DaemonClient, method: str, params: dict[str, Any]) -> dict[str, Any]:
    try:
        return await client.request(method, params, timeout=LIST_TIMEOUT)
    except CodexError:
        raise
    except RcError as exc:
        raise RcError("agent_unavailable", "Codex does not answer on this device") from exc
