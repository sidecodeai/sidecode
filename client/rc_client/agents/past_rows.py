"""The rows of an older session, as the history the device stores for it (A81).

An agent's records are read through the translator that follows them live, which says a block again
whenever more of it is known, streams a text in pieces, and takes the time from the clock. What is
stored of a session that is over is each block once, where it first stood, as it ended up, at the
time its row was written. A call nobody saw the end of was cut off: nothing runs in the session.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..events import BLOCK_KINDS
from .base import Emit

# What of a translator's output is a row of the conversation, beside its blocks.
_LINES = frozenset({"notice", "error"})
TODOS = "todos"


@dataclass(slots=True)
class _Row:
    kind: str
    fields: dict[str, Any]
    first: int
    last: int
    # The times inside it are the agent's own.
    timed: bool
    # Only a piece of a text has come, which holds the block's place for the whole of it.
    begun: bool = False

    def emit(self) -> Emit:
        fields = {**self.fields, "ts": self.first}
        if self.kind == "tool_call":
            fields.update(self._call_times())
        return Emit(self.kind, fields)

    def _call_times(self) -> dict[str, Any]:
        if self.fields.get("status") == "running":
            return {"status": "cancelled", "started_at": self.first}
        if self.timed:
            return {}
        started = self.first
        if self.first == self.last:
            # A call read as one finished row has only the length its agent gave it.
            started -= max(0, int(self.fields.get("duration_ms") or 0))
        return {
            "started_at": started,
            "ended_at": self.last,
            "duration_ms": max(0, self.last - started),
        }


class HistoryRows:
    """Collects what a translator says of a session's rows, and gives it back once each."""

    def __init__(self, before: int) -> None:
        # The time of a row that has none: that of the row before it, `before` at the start.
        self._now = before
        self._rows: list[_Row] = []
        self._blocks: dict[str, _Row] = {}
        self._todos: _Row | None = None

    def add(self, emits: Iterable[Emit], at: int | None) -> None:
        """Take what one row of the agent's, written at `at`, was translated to."""
        if at is not None:
            self._now = at
        for emit in emits:
            own = emit.fields.get("ts")
            when = own if isinstance(own, int) else self._now
            timed = isinstance(own, int)
            row = _Row(emit.kind, emit.fields, when, when, timed=timed, begun=emit.delta)
            if emit.kind == TODOS:
                self._todos = row
            elif emit.kind in BLOCK_KINDS:
                self._block(str(emit.fields.get("block_id") or ""), row)
            elif emit.kind in _LINES:
                self._rows.append(row)

    def _block(self, block_id: str, row: _Row) -> None:
        held = self._blocks.get(block_id)
        if held is None:
            self._blocks[block_id] = row
            self._rows.append(row)
            return
        if row.begun:
            return
        held.kind, held.fields, held.last, held.timed = row.kind, row.fields, row.last, row.timed
        held.begun = False

    def events(self) -> list[Emit]:
        rows = [*self._rows, self._todos] if self._todos is not None else self._rows
        return [row.emit() for row in rows if not row.begun]
