"""`SessionActivity` (A73, PROTOCOL §4.4): the one line a list draws under a session's title."""

from __future__ import annotations

from dataclasses import dataclass

from ..frames import Frame

#: The name of the field on a `Session`, the gateway's alone.
FIELD = "activity"

STEP = "step"
THINK = "think"
WRITE = "write"
ASK = "ask"
REPLY = "reply"
FAILED = "failed"
LIMIT = "limit"

#: The kinds that follow each other every few moments of a turn, which apps are sent at a pace.
PACED_KINDS = frozenset({STEP, THINK, WRITE})


@dataclass(frozen=True, slots=True)
class Activity:
    kind: str
    #: When it began, on the device's clock.
    at: int
    tool_kind: str = ""
    text: str = ""
    #: Of a command: `text` is what the agent says it is for, and not the command.
    described: bool = False
    resets_at: int | None = None

    def wire(self) -> Frame:
        frame: Frame = {"kind": self.kind}
        if self.tool_kind:
            frame["tool_kind"] = self.tool_kind
        if self.text:
            frame["text"] = self.text
        if self.described:
            frame["described"] = True
        if self.kind == LIMIT:
            frame["resets_at"] = self.resets_at
        frame["at"] = self.at
        return frame
