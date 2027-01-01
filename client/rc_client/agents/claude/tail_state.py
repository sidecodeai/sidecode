"""Where the reader of a transcript stands, as the record of a stop keeps it (amendment A86).

A reader that begins in the middle of a file knows nothing of the turn under way: who began it,
which of its tools are still at work, what the next row goes on from. The one that reads on after a
restart is given what the last one knew, and says of every row what that one would have said.

The mirror leaves a reader only when its last pass came to its end, so its offset is behind the last
row that was said, and nothing after it is skipped or said twice.
"""

from __future__ import annotations

import time
from dataclasses import asdict
from typing import Any

from ...sessions.limits import LimitStop
from .transcripts import TranscriptTailer

_PLAIN = (
    "awaiting_reply",
    "turn_trigger",
    "typed",
    "stop_reason",
    "last_message",
    "steered",
    "expanding",
    "compacting",
    "turns",
)


def pack(tailer: TranscriptTailer) -> dict[str, Any]:
    """The reader as JSON values, with those of the tools it has read that are still open."""
    packed: dict[str, Any] = {name: getattr(tailer, name) for name in _PLAIN}
    packed["path"], packed["cwd"], packed["offset"] = tailer.path, tailer.cwd, tailer.offset
    packed["open_calls"] = sorted(tailer.open_calls)
    packed["tools"] = {
        name: record for name, record in tailer.tools.items() if name in tailer.open_calls
    }
    packed["limit"] = asdict(tailer.limit) if tailer.limit is not None else None
    packed["names_for"] = max(0.0, tailer.names.until - time.monotonic())
    return packed


def unpack(packed: dict[str, Any]) -> TranscriptTailer:
    """The reader again; raises for what is none."""
    tailer = TranscriptTailer(path=str(packed["path"]), cwd=str(packed["cwd"]))
    for name in _PLAIN:
        if name in packed:
            setattr(tailer, name, packed[name])
    tailer.offset = int(packed["offset"])
    tailer.open_calls = set(packed.get("open_calls") or ())
    tailer.tools = dict(packed.get("tools") or {})
    limit = packed.get("limit")
    tailer.limit = LimitStop(**limit) if limit else None
    tailer.names.until = time.monotonic() + float(packed.get("names_for") or 0.0)
    return tailer
