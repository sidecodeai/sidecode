"""Per-session event publication.

Everything a session says to the gateway goes through here so that `seq`
allocation, delta coalescing, size bounds, persistence and the `Session`
summary stay consistent with one another.
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from ..agents.base import Emit
from ..agents.roster import all_over
from ..attachments import without_paths
from ..events import BLOCK_KINDS, DELTA_FLUSH_MS, bound_event, should_store
from ..ids import block_uuid
from ..jsontext import whole_value
from ..logging_setup import logger
from ..models import UNSET, Session, SessionState, now_ms
from ..registry import Registry
from .busy import BUSY_STATES
from .limits import LimitStop, TurnEnd

log = logger("rc_client.channel")

Publisher = Callable[[dict[str, Any]], Awaitable[None]]
# What a finished turn reports to whoever schedules resumes: the session it
# belongs to, and how it ended, at the usage limit or not (amendment A35).
TurnEndHook = Callable[[Session, TurnEnd], Awaitable[None]]
FLUSH_INTERVAL = DELTA_FLUSH_MS / 1000.0
# How many rows of an older session are stored at a time.
RESTORE_BATCH = 100
_TOKEN_COUNTS = ("input_tokens", "output_tokens", "total_tokens")


def _has_counts(usage: dict[str, Any]) -> bool:
    """True when a usage payload actually measured something."""
    return any(int(usage.get(key) or 0) > 0 for key in _TOKEN_COUNTS)


def todo_counts(items: list[dict[str, Any]]) -> dict[str, int] | None:
    """`Session.todos` for the items of a list; none for an empty one."""
    done = sum(1 for item in items if item.get("status") == "completed")
    return {"total": len(items), "done": done} if items else None


class SessionChannel:
    def __init__(self, registry: Registry, session: Session, publish: Publisher) -> None:
        self.registry = registry
        self.session = session
        self._publish = publish
        self._lock = asyncio.Lock()
        self._pending: dict[str, dict[str, Any]] = {}
        self._flusher: asyncio.Task[None] | None = None
        self._closed = False
        # Set while the session is being closed on the person's word (A39). The
        # agent's last words arrive during it — a turn ending, a status going
        # idle — and none of them is a session coming back to life.
        self.closing = False
        # Set by the hub to the resume scheduler (amendment A35, 7.2). A channel
        # nobody wired one into simply ends its turns.
        self.on_turn_end: TurnEndHook | None = None
        # Set by the hub to hear that this session's queue changed, before the change is said.
        self.on_queue_change: Callable[[Session], None] | None = None
        # Seeded from the registry so a resumed session keeps the ordering its
        # already-delivered blocks were given. Read when the session first
        # writes a block: read for every session as the device started, it was
        # every event the device had stored, before the link could come up.
        self._first_seq: dict[str, int] | None = None
        # Where the texts began that are still being written: history has a text once it is whole,
        # so the next client is told of these (A86).
        self.begun: dict[str, int] = {}

    # ------------------------------------------------------------- lifecycle

    async def close(self) -> None:
        self._closed = True
        if self._flusher is not None:
            self._flusher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._flusher
            self._flusher = None
        await self.flush_all()

    # ---------------------------------------------------------------- events

    async def emit(self, kind: str, **fields: Any) -> dict[str, Any]:
        """Publish one non-streaming event, flushing that block's deltas first.

        An error is the agent's own sentence and may quote the prompt it was
        given, so the paths of attachments come off it (A49).
        """
        if kind == "error" and isinstance(fields.get("message"), str):
            fields["message"] = without_paths(fields["message"])
        block_id = fields.get("block_id")
        if isinstance(block_id, str):
            await self.flush_block(block_id)
        async with self._lock:
            return await self._write(kind, fields)

    async def emit_delta(self, kind: str, block_id: str, delta: str, **fields: Any) -> None:
        """Buffer a streaming append; flushed at most every 80 ms per block."""
        if not delta:
            return
        async with self._lock:
            entry = self._pending.get(block_id)
            if entry is None:
                entry = {"kind": kind, "delta": "", "fields": dict(fields), "due": 0.0}
                self._pending[block_id] = entry
            entry["delta"] = str(entry["delta"]) + delta
        self._flush_soon()

    async def flush_block(self, block_id: str) -> None:
        async with self._lock:
            entry = self._pending.pop(block_id, None)
            if entry is None:
                return
            fields = dict(entry["fields"])
            fields["block_id"] = block_id
            fields["delta"] = entry["delta"]
            # The schema requires `done` on both streaming kinds; a delta is by
            # definition not the final event for its block.
            fields["done"] = False
            await self._write(str(entry["kind"]), fields)

    async def flush_all(self) -> None:
        for block_id in list(self._pending):
            await self.flush_block(block_id)

    def _flush_soon(self) -> None:
        """Have the pending deltas flushed within the interval, starting the flusher if it sleeps.

        The flusher runs only while there is something to flush: a task
        waking every 80 ms for every session the device knows cost more than
        the streaming it was there for.
        """
        if self._closed or (self._flusher is not None and not self._flusher.done()):
            return
        self._flusher = asyncio.create_task(self._flush_loop())

    async def _flush_loop(self) -> None:
        while not self._closed:
            await asyncio.sleep(FLUSH_INTERVAL)
            await self.flush_all()
            if not self._pending:
                # Nothing was added while that flush ran, so the flusher sleeps
                # until a delta wakes it; nothing is awaited between the check
                # and the reset, so no delta can come in between.
                self._flusher = None
                return

    async def restore(self, events: Sequence[Emit]) -> None:
        """Store the history an older session comes with, each row at its own time (A81).

        Nobody is sent any of it: an app reads it with `session.history`, as it reads everything
        from before it looked. The loop gets a turn between the batches, for there can be
        thousands of rows. One that cannot be stored costs itself alone.
        """
        async with self._lock:
            for first in range(0, len(events), RESTORE_BATCH):
                for event in events[first : first + RESTORE_BATCH]:
                    try:
                        self._record(event.kind, event.fields)
                    except (TypeError, ValueError, RecursionError):
                        log.exception("a row of an older session was left out", kind=event.kind)
                await asyncio.sleep(0)

    async def _write(self, kind: str, fields: dict[str, Any]) -> dict[str, Any]:
        wire = self._record(kind, fields)
        await self._publish(
            {"type": "session.event", "session_id": self.session.session_id, "event": wire}
        )
        return wire

    def _record(self, kind: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Number an event and store it, if history has it; what goes on the wire of it."""
        seq = self.registry.next_seq(self.session.session_id)
        payload = whole_value(fields)
        for key in ("block_id", "parent_block_id"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                payload[key] = block_uuid(value)
        block_id = payload.get("block_id")
        if isinstance(block_id, str) and kind in BLOCK_KINDS:
            # Amendment A8: blocks stay where they first appeared, even when a
            # long-running one is replaced much later.
            if self._first_seq is None:
                self._first_seq = self.registry.first_seqs(self.session.session_id) | self.begun
            payload["first_seq"] = self._first_seq.setdefault(block_id, seq)
        full = {"seq": seq, "ts": now_ms(), "kind": kind, **payload}
        wire = bound_event(full)
        self.session.last_seq = seq
        if should_store(wire):
            self.registry.store_event(self.session.session_id, wire, full)
            self.begun.pop(str(block_id), None)
        elif "first_seq" in payload:
            self.begun[str(block_id)] = payload["first_seq"]
        return wire

    # ------------------------------------------------------------ summaries

    async def publish_summary(self, *, touch: bool = True) -> None:
        """Publish the summary, which moves the session up the list unless `touch` is False.

        A change that is not activity — a rename (A55) — keeps `updated_at`, so
        the row stays where it was.
        """
        if touch:
            self.session.updated_at = now_ms()
        self.session.subagents = self._subagents_now(self.session.subagents)
        self.registry.upsert_session(self.session)
        await self._publish({"type": "session.updated", "session": self.session.to_dict()})

    async def set_state(self, state: SessionState, detail: str | None = None) -> None:
        if state == "running":
            # Amendment A15: a turn is under way, wherever it was started from.
            await self.revive()
        if self.session.state == state and self.session.state_detail == detail:
            return
        self.session.state = state
        self.session.state_detail = detail
        fields: dict[str, Any] = {"state": state}
        if detail:
            fields["detail"] = detail
        await self.emit("status", **fields)
        await self.publish_summary()

    async def revive(self, state: SessionState = "idle") -> None:
        """Amendment A15: a session that is working again is not archived.

        `hub.load` reads an archived session back as `stopped`, which is true
        right up to the moment something drives it; leaving that behind would
        show a live session as a dead one. Publishing the summary is what moves
        the row out of the Archive in the apps, so it is not optional.

        A session being closed is the one thing this never speaks for (A39):
        what the agent says while it is being stopped is the end of it, not a
        session coming back to life.
        """
        if self.closing or not self.session.archived:
            return
        self.session.archived = False
        if self.session.state == "stopped":
            self.session.state = state
            self.session.state_detail = None
        await self.publish_summary()

    async def set_meta(self, **fields: Any) -> None:
        """Apply a partial `Session` update and mirror it as a `meta` event.

        A field the caller did not mention is `UNSET`, or simply absent. `None`
        is a value, which is how a session goes back to its agent's standard
        speed (amendment A21).
        """
        await self._merge(fields, touch=True)

    async def set_title(self, title: str) -> None:
        """A rename (A55): the title changes, and the session keeps its place in the list."""
        await self._merge({"title": title}, touch=False)

    async def _merge(self, fields: dict[str, Any], *, touch: bool) -> None:
        changed: dict[str, Any] = {}
        for key, value in fields.items():
            if value is UNSET:
                continue
            value = whole_value(value)
            if getattr(self.session, key, None) != value:
                setattr(self.session, key, value)
                changed[key] = value
        if not changed:
            return
        await self.emit("meta", **changed)
        await self.publish_summary(touch=touch)

    async def notice(self, level: str, text: str) -> None:
        await self.emit("notice", level=level, text=text)

    async def error(
        self, message: str, code: str | None = None, block_id: str | None = None
    ) -> None:
        """An `error` row; `block_id` names the block it belongs to, which apps replace (5.14)."""
        fields: dict[str, Any] = {"message": message}
        if code:
            fields["code"] = code
        if block_id:
            fields["block_id"] = block_id
        await self.emit("error", **fields)

    async def resume(
        self,
        status: str,
        at: int | None = None,
        estimated: bool | None = None,
        attempts: int | None = None,
        reason: str | None = None,
    ) -> None:
        """One step of a resume after a usage limit, as a timeline row (A35, 5.15)."""
        fields: dict[str, Any] = {"status": status}
        if at is not None:
            fields["at"] = at
        if estimated is not None:
            fields["estimated"] = estimated
        if attempts is not None:
            fields["attempts"] = attempts
        if reason:
            fields["reason"] = reason
        await self.emit("resume", **fields)

    async def publish_queue(self, pending: list[dict[str, Any]]) -> None:
        self.session.queued = len(pending)
        if self.on_queue_change is not None:
            self.on_queue_change(self.session)
        await self.emit("queue", pending=pending)
        await self.publish_summary()

    async def publish_todos(self, items: list[dict[str, Any]]) -> None:
        await self.emit("todos", items=items)
        self.session.todos = todo_counts(items)
        await self.publish_summary()

    async def publish_subagents(self, subagents: dict[str, Any] | None) -> None:
        """Say how the session's subagents are, where that changed (A76).

        It is no activity of the session's: the row stays where it is listed.
        """
        subagents = self._subagents_now(subagents)
        if subagents == self.session.subagents:
            return
        self.session.subagents = subagents
        await self.publish_summary(touch=False)

    def _subagents_now(self, subagents: dict[str, Any] | None) -> dict[str, Any] | None:
        """Nobody's session has nobody at work in it, whatever was last heard of them."""
        held = self.session.control != "none" or self.session.state in BUSY_STATES
        return subagents if held else all_over(subagents)

    # ----------------------------------------------------------------- turns

    async def begin_turn(self, trigger: str) -> str:
        await self.revive()
        turn_id = str(uuid.uuid4())
        self.session.turn = {"turn_id": turn_id, "started_at": now_ms()}
        await self.emit("turn_started", turn_id=turn_id, trigger=trigger)
        await self.set_state("running")
        return turn_id

    async def end_turn(
        self,
        stop_reason: str,
        duration_ms: int,
        usage: dict[str, Any] | None = None,
        limit: LimitStop | None = None,
        typed: bool = False,
    ) -> None:
        """End the turn, saying so it was the vendor's usage limit when it was.

        `limit` is only ever set beside `stop_reason: "error"` (A35, 5.9), and
        the hook that follows is what schedules the session's resume. `typed` is
        for that hook alone (`TurnEnd`).
        """
        turn = self.session.turn or {}
        turn_id = str(turn.get("turn_id") or uuid.uuid4())
        fields: dict[str, Any] = {
            "turn_id": turn_id,
            "stop_reason": stop_reason,
            "duration_ms": duration_ms,
        }
        if limit is not None:
            fields["limit"] = limit.to_dict()
        if usage and _has_counts(usage):
            merged = dict(self.session.usage or {})
            merged.update(usage)
            self.session.usage = merged
            fields["usage"] = merged
        elif self.session.usage:
            # An interrupted turn reports zeros for everything it never billed.
            # Overwriting with those would erase the session's real totals.
            fields["usage"] = dict(self.session.usage)
        self.session.turn = None
        await self.flush_all()
        await self.emit("turn_completed", **fields)
        # A text that was broken off gets no end.
        self.begun.clear()
        await self.set_state("idle")
        if self.on_turn_end is not None:
            await self.on_turn_end(self.session, TurnEnd(stop_reason, limit, typed))
