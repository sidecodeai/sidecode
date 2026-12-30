"""Resuming a session the vendor's usage limit stopped (amendment A35, 7.2).

The device ends such a turn with `stop_reason: "error"` and a `LimitStop`
(`limits.py`), and when the account's `resume_after_limit` is on this schedules
one resume a minute after the window resets, keeps it in the registry so a
restart does not lose it, and sends one fixed sentence into the session when the
time comes. Every step is a `resume` event and a new `Session.resume`.

The switch is the account's and lives on the gateway, which sends it as the
`preferences` frame after `hello_ack` and on every change; the last value is
kept in the registry so a device that is offline when a limit is reached still
knows what the person asked for. Absent means off.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..errors import AgentStarting, RcError, TerminalNotReady
from ..logging_setup import logger
from ..models import Session, SessionResume, now_ms
from ..rounds import run_round
from .busy import BUSY_STATES
from .limits import FIVE_HOURS, LimitStop

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .hub import SessionHub

log = logger("rc_client.resume")

# The prompt, verbatim from PROTOCOL 7.2. The same on every device, never
# edited per session: the agent knows what it was doing, and a longer
# instruction would steer it.
RESUME_PROMPT = (
    "The usage limit has reset. Continue where you left off, "
    "and let any subagents you started continue their work."
)

# Where the preference is kept between connections.
PREFERENCE_KEY = "preferences.resume_after_limit"
# How long after the reset the prompt goes out, and how often pending resumes
# are looked at: a machine that slept through the time fires on waking.
LEAD_MS = 60 * 1000
CHECK_INTERVAL = 30.0
# A person may move a resume no closer than a minute and no further than eight
# days (PROTOCOL 6.3).
MIN_AHEAD_MS = 60 * 1000
MAX_AHEAD_MS = 8 * 24 * 60 * 60 * 1000
# How many resumed turns may run into the limit again before the device stops.
MAX_ATTEMPTS = 3
# `at` of a resume that has been sent: the record stays only to count the
# attempts, and nothing is pending on the session.
FIRED = 0
# A resume that could not go because the terminal that held the session is not there yet is tried
# again after this, and given up on after this many tries (`_fire`).
DEFER_MS = 60 * 1000
MAX_DEFERRALS = 3
# Controls a limit stop schedules a resume for. A `terminal` session gets none:
# the device has no way in.
RESUMABLE_CONTROL = frozenset({"remote", "shared"})

TERMINAL_CLOSED = "The terminal that owned this session was closed."
PERSON_SENT = "you sent a message"
ALREADY_RUNNING = "the session is running again"
SWITCHED_OFF = "resuming after the limit reset was switched off"
OUT_OF_ATTEMPTS = "the usage limit was reached three times"
CONTINUES_ITSELF = "Claude Code continues by itself once the limit resets"


@dataclass(slots=True)
class PendingResume:
    """One stored resume: what the wire carries, plus who held the session.

    `control` is the session's control when the resume was scheduled, which is
    the only way to tell a terminal that has since been closed from a session
    the device runs itself.
    """

    session_id: str
    at: int
    estimated: bool = False
    attempts: int = 0
    window_minutes: int | None = None
    control: str = "remote"

    @property
    def pending(self) -> bool:
        return self.at > FIRED

    def to_wire(self) -> SessionResume:
        return SessionResume(
            at=self.at,
            estimated=self.estimated,
            attempts=self.attempts,
            window_minutes=self.window_minutes,
        )


class ResumeScheduler:
    """The device's side of PROTOCOL 7.2: one loop, one record per session."""

    def __init__(self, hub: SessionHub, clock: Callable[[], int] = now_ms) -> None:
        self.hub = hub
        self.registry = hub.registry
        self._clock = clock
        self._records: dict[str, PendingResume] = {}
        # How many times each session's resume has been put off for a terminal that was not ready.
        self._deferred: dict[str, int] = {}
        self._enabled = False
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------- lifecycle

    @property
    def enabled(self) -> bool:
        return self._enabled

    def load(self) -> None:
        """Read the switch and every stored resume back, after `SessionHub.load`."""
        self._enabled = self.registry.get_kv(PREFERENCE_KEY) == "1"
        for row in self.registry.load_resumes():
            record = PendingResume(**row)
            entry = self.hub.entries.get(record.session_id)
            if entry is None:
                # The session is gone; so is anything that was pending for it.
                self.registry.delete_resume(record.session_id)
                continue
            self._records[record.session_id] = record
            if record.pending:
                entry.session.resume = record.to_wire()

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="resume-scheduler")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _loop(self) -> None:
        while True:
            # Never cut off: a resume is stored as sent before its prompt goes out, so a pass
            # stopped in between would lose it.
            await run_round(self.tick, log, "the resume scheduler failed a pass", limit=None)
            await asyncio.sleep(CHECK_INTERVAL)

    # ------------------------------------------------------------ preference

    async def set_enabled(self, enabled: bool) -> None:
        """Apply the account's switch. Turning it off cancels every resume."""
        self.registry.set_kv(PREFERENCE_KEY, "1" if enabled else "0")
        if enabled == self._enabled:
            return
        self._enabled = enabled
        if enabled:
            # Turning it on schedules nothing for stops that already happened.
            return
        for record in list(self._records.values()):
            await self._forget(record, "cancelled" if record.pending else None, SWITCHED_OFF)

    # ----------------------------------------------------------- turn ending

    async def on_turn_end(self, session: Session, limit: LimitStop | None) -> None:
        """Every turn reports here; only one that hit the limit schedules a resume.

        None is due where Claude Code has said that it goes on by itself (A63).
        """
        entry = self.hub.entries.get(session.session_id)
        shared = entry.shared if entry is not None else None
        if limit is None:
            if shared is not None:
                shared.goes_on = False
            record = self._records.get(session.session_id)
            if record is not None and not record.pending:
                # The session got past the limit, so the attempts start again.
                await self._forget(record, None, "")
            return
        if shared is None or not shared.goes_on:
            await self._schedule_after_limit(session, limit)

    async def _schedule_after_limit(self, session: Session, limit: LimitStop) -> None:
        if not self._enabled or session.control not in RESUMABLE_CONTROL:
            return
        entry = self.hub.entries.get(session.session_id)
        if entry is None:
            return
        previous = self._records.get(session.session_id)
        attempts = previous.attempts + 1 if previous is not None else 0
        if attempts >= MAX_ATTEMPTS:
            assert previous is not None
            await self._forget(previous, "dropped", OUT_OF_ATTEMPTS)
            return
        record = PendingResume(
            session_id=session.session_id,
            at=self._at_for(limit),
            estimated=limit.resets_at_ms is None,
            attempts=attempts,
            window_minutes=limit.window_minutes,
            control=session.control,
        )
        status = "rescheduled" if previous is not None else "scheduled"
        await self._remember(record, status)

    def _at_for(self, limit: LimitStop) -> int:
        """A minute after the reset, or the window's length from now (7.2)."""
        if limit.resets_at_ms is not None:
            return limit.resets_at_ms + LEAD_MS
        minutes = limit.window_minutes or FIVE_HOURS
        return self._clock() + minutes * 60 * 1000

    # -------------------------------------------------------------- requests

    async def set_request(self, params: dict[str, Any]) -> dict[str, Any]:
        """`session.resume_set`: schedule a resume, or move the pending one."""
        entry = self.hub.entry(str(params.get("session_id") or ""))
        at = params.get("at")
        if isinstance(at, bool) or not isinstance(at, int | float):
            raise RcError("bad_request", "at must be a timestamp in milliseconds")
        at = int(at)
        now = self._clock()
        if at < now + MIN_AHEAD_MS:
            raise RcError("bad_request", "a resume must be at least a minute ahead")
        if at > now + MAX_AHEAD_MS:
            raise RcError("bad_request", "a resume must be within eight days")
        session = entry.session
        if session.state in BUSY_STATES:
            raise RcError("conflict", "wait for the turn to finish")
        if session.control == "terminal":
            raise RcError("conflict", "controlled by the terminal on this device")
        previous = self._records.get(session.session_id)
        record = PendingResume(
            session_id=session.session_id,
            at=at,
            estimated=False,
            attempts=previous.attempts if previous is not None else 0,
            window_minutes=previous.window_minutes if previous is not None else None,
            control=session.control,
        )
        status = "rescheduled" if previous is not None and previous.pending else "scheduled"
        await self._remember(record, status)
        return {"session": session.to_dict()}

    async def cancel_request(self, params: dict[str, Any]) -> dict[str, Any]:
        """`session.resume_cancel`: remove the pending resume; idempotent."""
        entry = self.hub.entry(str(params.get("session_id") or ""))
        record = self._records.get(entry.session.session_id)
        if record is not None:
            await self._forget(record, "cancelled" if record.pending else None, "")
        return {"session": entry.session.to_dict()}

    async def continues_itself(self, session_id: str) -> None:
        """The CLI said it goes on by itself once the limit resets: no prompt of the device's (A63).

        Its own transcript says so at the stop, and after "Wait here" is taken in
        its usage-limit menu; a prompt then would be a second continue.
        """
        record = self._records.get(session_id)
        if record is None or not record.pending:
            return
        await self._forget(record, "cancelled", CONTINUES_ITSELF)

    async def waits_after_all(self, session: Session, limit: LimitStop | None) -> None:
        """The CLI said it does not go on by itself any more: the resume is ours again (A63).

        Not once the limit has reset: whoever called it off then is at the terminal.
        """
        record = self._records.get(session.session_id)
        if record is not None and record.pending:
            return
        if limit is None or limit.resets_at_ms is None or limit.resets_at_ms <= self._clock():
            return
        await self._schedule_after_limit(session, limit)

    async def cancelled_by_person(self, session_id: str) -> None:
        """A message or a command the person sent: they got there first (6.3)."""
        record = self._records.get(session_id)
        if record is None or not record.pending:
            return
        await self._forget(record, "cancelled", PERSON_SENT)

    # --------------------------------------------------------------- firing

    async def tick(self) -> None:
        """Send every resume whose time has passed, one pass, in time order."""
        async with self._lock:
            now = self._clock()
            due = [
                record
                for record in sorted(self._records.values(), key=lambda item: item.at)
                if record.pending and record.at <= now and self._agent_started(record)
            ]
            for record in due:
                await self._fire(record)

    def _agent_started(self, record: PendingResume) -> bool:
        """Whether the session's agent has started, so the resume can be sent through it.

        After a restart each agent starts in the background, and a resume that falls due before
        its agent has waits for a later pass rather than fail on an agent not asked about yet.
        """
        entry = self.hub.entries.get(record.session_id)
        return entry is None or self.hub.may_act(entry.session.agent)

    async def _fire(self, record: PendingResume) -> None:
        entry = self.hub.entries.get(record.session_id)
        if entry is None:
            self._records.pop(record.session_id, None)
            self.registry.delete_resume(record.session_id)
            return
        session = entry.session
        if session.state in BUSY_STATES:
            await self._forget(record, "cancelled", ALREADY_RUNNING)
            return
        if record.control == "shared" and session.control == "none":
            # Just after a restart every session reads as held by nobody until the scan finds its
            # CLI and its bridge dials back, so this is put off like a terminal that is not ready.
            # One that really was closed is dropped once the tries are spent.
            await self._defer(record, TERMINAL_CLOSED)
            return
        record.at = FIRED
        self._store(record)
        session.resume = None
        await entry.channel.resume("fired")
        await entry.channel.publish_summary()
        try:
            await self.hub.send(
                {"session_id": record.session_id, "text": RESUME_PROMPT, "mode": "auto"},
                source="resume",
            )
        except RcError as exc:
            if isinstance(exc, (TerminalNotReady, AgentStarting)) or exc.code == "conflict":
                # The terminal that holds the session has not reconnected, the session still
                # reads as the terminal's, or its agent is still being reached: a restart's wait,
                # which a minute may end.
                await self._defer(record, exc.message)
            else:
                await self._forget(record, "dropped", exc.message)
        else:
            self._deferred.pop(record.session_id, None)

    async def _defer(self, record: PendingResume, reason: str) -> None:
        """The terminal that held the session is not there yet: try again shortly.

        Nobody is going to ask for this resume again, and the wait is a restart's, so it is put
        off a minute at a time, a few times, before it is given up on.
        """
        tries = self._deferred.get(record.session_id, 0) + 1
        if tries > MAX_DEFERRALS:
            await self._forget(record, "dropped", reason)
            return
        self._deferred[record.session_id] = tries
        record.at = self._clock() + DEFER_MS
        await self._remember(record, "rescheduled")

    # --------------------------------------------------------------- records

    async def _remember(self, record: PendingResume, status: str) -> None:
        """Store a resume, publish its step and put it on the session."""
        entry = self.hub.entries.get(record.session_id)
        if entry is None:
            return
        self._records[record.session_id] = record
        self._store(record)
        entry.session.resume = record.to_wire()
        await entry.channel.resume(
            status,
            at=record.at,
            estimated=record.estimated,
            attempts=record.attempts if status == "rescheduled" else None,
        )
        await entry.channel.publish_summary()

    async def _forget(self, record: PendingResume, status: str | None, reason: str) -> None:
        """Drop a record, saying why when the apps are owed a row."""
        self._records.pop(record.session_id, None)
        self._deferred.pop(record.session_id, None)
        self.registry.delete_resume(record.session_id)
        entry = self.hub.entries.get(record.session_id)
        if entry is None:
            return
        entry.session.resume = None
        if status is None:
            return
        await entry.channel.resume(status, reason=reason)
        await entry.channel.publish_summary()

    def _store(self, record: PendingResume) -> None:
        self.registry.save_resume(
            record.session_id,
            record.at,
            record.estimated,
            record.attempts,
            record.window_minutes,
            record.control,
        )
