"""Session events as a device sends them, numbered and timed as they are made.

A block's events share a `block_id`, and each carries where the block began (A8), as a device's do.
"""

from __future__ import annotations

import re
from typing import Any

from rc_gateway.activity.reader import SessionReader

Event = dict[str, Any]
#: The device's clock at the first event. Each event after it is a second later.
START = 1_798_000_000_000


class Timeline:
    """Makes one session's events in order."""

    def __init__(self, seq: int = 0) -> None:
        self.seq = seq
        self._first: dict[str, int] = {}

    @property
    def now(self) -> int:
        """The time of the event made last."""
        return START + self.seq * 1000

    def event(self, kind: str, **fields: Any) -> Event:
        self.seq += 1
        block_id = fields.get("block_id")
        if isinstance(block_id, str):
            fields.setdefault("first_seq", self._first.setdefault(block_id, self.seq))
        return {"seq": self.seq, "ts": self.now, "kind": kind, **fields}

    def started(self) -> Event:
        return self.event("turn_started", turn_id="t", trigger="remote")

    def completed(self, stop_reason: str = "completed", **fields: Any) -> Event:
        return self.event(
            "turn_completed", turn_id="t", stop_reason=stop_reason, duration_ms=1, **fields
        )

    def status(self, state: str, **fields: Any) -> Event:
        return self.event("status", state=state, **fields)

    def writing(self, delta: str, block_id: str = "text") -> Event:
        return self.event("assistant_text", block_id=block_id, delta=delta, done=False)

    def said(self, text: str, block_id: str = "text", **fields: Any) -> Event:
        return self.event("assistant_text", block_id=block_id, text=text, done=True, **fields)

    def thinking(self, *, done: bool = False) -> Event:
        words = {"text": "hm"} if done else {"delta": "hm"}
        return self.event("thinking", block_id="thought", done=done, **words)

    def tool(
        self,
        block_id: str,
        title: str,
        *,
        tool_kind: str = "shell",
        status: str = "running",
        **fields: Any,
    ) -> Event:
        return self.event(
            "tool_call",
            block_id=block_id,
            tool="Tool",
            tool_kind=tool_kind,
            title=title,
            status=status,
            **fields,
        )

    def approval(
        self,
        request_id: str,
        title: str,
        *,
        tool_kind: str = "shell",
        status: str = "pending",
        **fields: Any,
    ) -> Event:
        return self.event(
            "approval",
            block_id=f"block-{request_id}",
            request_id=request_id,
            tool="Tool",
            tool_kind=tool_kind,
            title=title,
            status=status,
            options=[],
            **fields,
        )

    def question(self, request_id: str, prompt: str, *, status: str = "pending") -> Event:
        return self.event(
            "question",
            block_id=f"block-{request_id}",
            request_id=request_id,
            questions=[{"id": "q", "prompt": prompt}, {"id": "q2", "prompt": "And then?"}],
            status=status,
        )

    def error(self, message: str, **fields: Any) -> Event:
        return self.event("error", message=message, **fields)


def asked(say: Timeline) -> Event:
    """What the person typed in a terminal."""
    return say.event("user_message", block_id=f"prompt-{say.seq}", text="go", source="terminal")


def handed_to_a_shell(command: str) -> str:
    """What Codex titles ``command`` with: the call of the shell that runs it, as Codex quotes it.

    Each run of characters goes in single quotes if they can hold it, and else in double ones.
    """
    word, at = "", 0
    while at < len(command):
        single, double = (_run(plain, command, at) for plain in (r"[^'\\]*", r"[^$`!]*"))
        if len(single) >= len(double):
            word += f"'{single}'"
        else:
            word += '"' + re.sub(r'(["\\])', r"\\\1", double) + '"'
        at += max(len(single), len(double))
    return f"/bin/zsh -lc {word}"


def _run(characters: str, text: str, at: int) -> str:
    found = re.compile(characters).match(text, at)
    return found.group() if found is not None else ""


def line(reader: SessionReader) -> dict[str, Any] | None:
    """The reader's line as an app receives it."""
    return None if reader.activity is None else reader.activity.wire()
