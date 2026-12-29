"""Every session's activity as the gateway knows it now, and its way to the account's apps (A73).

The table is memory only. It is fed on the device's read loop, which therefore never waits here:
what an app is owed goes out in tasks of its own.

Apps learn of an activity from any frame that carries a session, and those frames are made and sent
at different moments. So none of them carries a value of its own: `laid_over` puts the current one
in as the frame joins the socket's queue, and what an app is sent is never older than what it was
sent before.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from typing import Any

from ..frames import Frame, frame_type, int_field, object_field, text_field
from ..logging import logger
from .model import FIELD, PACED_KINDS, Activity
from .reader import RESTING_STATES, SessionReader, tells
from .table import ActivityTable, Entry

log = logger("rc_gateway.activity")

#: The least time between two frames about one session's steps, thinking and writing.
PACE_SECONDS = 2.0
#: Longer than any session's id. A device chooses it, and the table keeps it.
MAX_ID_CHARS = 200
#: How long such a change waits for the next. A call often follows the one before it within
#: moments, and without the wait apps would be told of the gap and hear of the call a pace later.
SETTLE_SECONDS = 0.2

FRAME = "session.activity"

#: The hub's way of sending a frame to one account's apps.
Broadcast = Callable[[str, Frame], Awaitable[None]]


class ActivityFeed:
    def __init__(
        self,
        broadcast: Broadcast,
        *,
        pace: float = PACE_SECONDS,
        settle: float = SETTLE_SECONDS,
        table: ActivityTable | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._broadcast = broadcast
        self._pace = pace
        self._settle = settle
        self._table = ActivityTable() if table is None else table
        self._clock = clock
        self._sleep = sleep
        self._tasks: set[asyncio.Task[None]] = set()

    # ---- what the hub tells it ----

    def on_event(self, owner: str, device_id: str, session_id: str, event: Frame) -> None:
        """One event of a session, in ``seq`` order, from the device that owns it."""
        entry = self._table.get(session_id)
        if entry is None or (entry.owner, entry.device_id) != (owner, device_id):
            if not owner or len(session_id) > MAX_ID_CHARS or not tells(event):
                return
            entry = self._table.enter(session_id, Entry(owner, device_id, SessionReader()))
        elif tells(event):
            self._table.touch(session_id)
        if not entry.archived and entry.reader.apply(event):
            self._changed(session_id, entry)

    def on_summary(self, session: Frame) -> None:
        """What a session's summary says that its events may not: archived, or at rest.

        ``session`` is as the device sent it, with the device's own ``last_seq``.
        """
        session_id = text_field(session, "session_id")
        entry = self._table.get(session_id)
        if entry is None:
            return
        if session.get("archived") is True:
            # The summary that says so tells the apps.
            entry.archived = True
            entry.reader = SessionReader(entry.reader.seq)
            entry.owed = False
            return
        entry.archived = False
        if int_field(session, "last_seq") != entry.reader.seq:
            # Older than events read here, or newer than some that were not: those say how the turn
            # ended. They are on their way, or `on_device_hello` finds that they are not.
            return
        at_rest = text_field(session, "state") in RESTING_STATES and not session.get("turn")
        if at_rest and entry.reader.rest():
            self._changed(session_id, entry)

    def on_device_hello(self, summaries: Iterable[Frame], fetching: Callable[[str], bool]) -> None:
        """A device is back: a session that went on without the gateway is not known any more.

        One whose missing events are being fetched is read on from them. `on_caught_up` follows
        once they are read, and `forget_missed` if they do not come.
        """
        for session in summaries:
            session_id = text_field(session, "session_id")
            if not fetching(session_id):
                self.forget_missed(session_id, int_field(session, "last_seq") or 0)

    def on_caught_up(self, session: Frame) -> None:
        """What a session did in an outage is read, up to ``session``, its summary in the hello.

        History has no `status`, and a turn the device only watched ends with nothing else. So the
        summary, which says what the last one said, is read in its place.
        """
        entry = self._table.get(text_field(session, "session_id"))
        if entry is None:
            return
        status = {
            "kind": "status",
            "seq": session.get("last_seq"),
            "state": session.get("state"),
            "detail": session.get("state_detail"),
        }
        if entry.reader.apply(status):
            self._changed(text_field(session, "session_id"), entry)
        self.on_summary(session)

    def forget_missed(self, session_id: str, last_seq: int) -> None:
        """The events of a session up to ``last_seq`` will not come any more.

        If some of them were not read, what was known of the session is wrong by now, or may be.
        """
        entry = self._table.get(session_id)
        if entry is None or last_seq <= entry.reader.seq:
            return
        known = entry.reader.activity
        entry.reader = SessionReader(entry.reader.seq)
        if known is not None:
            self._changed(session_id, entry)

    def drop(self, session_id: str) -> None:
        """The session is gone, and its frames with it."""
        self._table.drop(session_id)

    def stop(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        self._table.clear()

    # ---- what apps are sent ----

    def with_activity(self, username: str, session: Frame) -> Frame:
        """``session`` as one of ``username``'s apps receives it: the gateway's line or none.

        Whatever stands under the name already was never the gateway's to pass on.
        """
        activity = self._known(username, session)
        if activity is not None:
            return {**session, FIELD: activity.wire()}
        if FIELD not in session:
            return session
        return {name: value for name, value in session.items() if name != FIELD}

    def with_activities(self, username: str, sessions: Iterable[Frame]) -> list[Frame]:
        return [self.with_activity(username, session) for session in sessions]

    def laid_over(self, username: str, frame: Frame) -> Frame:
        """``frame`` with the activity as it is now, wherever it carries a session or the line."""
        kind = frame_type(frame)
        if kind == FRAME:
            activity = self._known(username, frame)
            return {**frame, FIELD: None if activity is None else activity.wire()}
        if kind == "session.updated":
            return self._over_session(username, frame)
        if kind == "reply":
            result = object_field(frame, "result")
            if result is not None and object_field(result, "session") is not None:
                return {**frame, "result": self._over_session(username, result)}
        return frame

    def _over_session(self, username: str, holder: Frame) -> Frame:
        session = object_field(holder, "session")
        if session is None:
            return holder
        return {**holder, "session": self.with_activity(username, session)}

    def _known(self, username: str, session: Frame) -> Activity | None:
        """The line of a session named by its ids, for the account that owns it and no other."""
        entry = self._table.get(text_field(session, "session_id"))
        if entry is None or entry.archived or session.get("archived") is True:
            return None
        if entry.owner != username or entry.device_id != text_field(session, "device_id"):
            return None
        return entry.reader.activity

    # ---- the frames of its own ----

    def _changed(self, session_id: str, entry: Entry) -> None:
        entry.owed = True
        if not _paced(entry.reader.activity):
            self._spawn(self._send_at_once(session_id, entry))
        elif entry.pacer is None:
            entry.pacer = self._spawn(self._keep_pace(session_id, entry))

    async def _keep_pace(self, session_id: str, entry: Entry) -> None:
        """Send the newest of a run of changes, a pace apart, until the last of them is out."""
        try:
            while entry.owed:
                await self._sleep(max(self._settle, entry.next_at - self._clock()))
                if entry.owed:
                    entry.next_at = self._clock() + self._pace
                    await self._send(session_id, entry)
        finally:
            entry.pacer = None

    async def _send_at_once(self, session_id: str, entry: Entry) -> None:
        # A change that has given way to a step or to thinking by now is the pacer's to send.
        if entry.owed and not _paced(entry.reader.activity):
            await self._send(session_id, entry)

    async def _send(self, session_id: str, entry: Entry) -> None:
        entry.owed = False
        if self._table.get(session_id) is not entry:
            return
        frame: Frame = {"type": FRAME, "device_id": entry.device_id, "session_id": session_id}
        try:
            # `laid_over` puts the line in, for each socket as its turn comes.
            await self._broadcast(entry.owner, {**frame, FIELD: None})
        except Exception:
            log.exception("session activity could not be sent", session_id=session_id)

    def _spawn(self, work: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task


def _paced(activity: Activity | None) -> bool:
    return activity is not None and activity.kind in PACED_KINDS
