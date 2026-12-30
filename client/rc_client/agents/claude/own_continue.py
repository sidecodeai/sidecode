"""Claude Code going on by itself after a usage limit, as it says so itself (A63, PROTOCOL 7.2).

From 2.1.234 on it continues a turn the limit stopped some minutes after the reset at most, which is
when the device would send its own resume. It says so, and says when it will not, in two kinds of
record of its own: an `informational` row of the transcript, and the answer to
`/rate-limit-options`. The words are read only there, never in anybody's message.

Recorded with 2.1.358:

- The row that it is set to continue comes a few milliseconds before or after the one of the stop.
- Where a turn it began that way meets the limit again, it is set to continue once more and says
  nothing. The third time it stops, and says that before the row of the stop.
- It continues 41 to 288 seconds after the reset, a multiple of 30 seconds after the stop. Taking
  "Stop and wait for limit to reset" in its menu does not change that, and it says nothing of it.
- A session the device runs through the SDK never continues by itself, and has no such row.

Why it no longer continues decides whose the resume is. Where it gave up by itself, ours is due
again. Where the person called it off, with Escape or in its menu, that is their word, and nothing
is sent for them. Some of its lines do not tell the two apart, "was turned off" among them, and
are taken for the person's: a session that waits is put right with one message, and a prompt nobody
wanted is not taken back.
"""

from __future__ import annotations

import re
from enum import Enum


class OwnContinue(Enum):
    """What it says it does once the limit resets."""

    GOES_ON = "goes_on"
    # It does not, for a reason of its own.
    GAVE_UP = "gave_up"
    # It does not, because the person called it off, or for a reason the line does not tell.
    CALLED_OFF = "called_off"
    # It does not, and neither does the session: Claude Code ended, or moved it elsewhere.
    LEFT = "left"


_GOES_ON = re.compile(
    r"(?:usage limit\b.*|claude code will )\bcontinu(?:e|ing) (?:automatically|now)\b",
    re.IGNORECASE,
)
_DOES_NOT = re.compile(r"(?:the )?automatic continue\b", re.IGNORECASE)
_LEFT = re.compile(r"\b(?:exited|moved to|to the cloud)\b", re.IGNORECASE)
_GAVE_UP = re.compile(r"automatic continue (?:stopped|did not run)\b|\brelaunched\b", re.IGNORECASE)
# What an answer is wrapped in, and the styles of the terminal.
_DRESS = re.compile(r"<local-command-stdout>|\x1b\[[0-9;]*m")


def told(text: str) -> OwnContinue | None:
    """What one of its own records says of it, or None for any other."""
    said = _DRESS.sub("", text).strip()
    if not _DOES_NOT.match(said):
        return OwnContinue.GOES_ON if _GOES_ON.match(said) else None
    if _LEFT.search(said):
        return OwnContinue.LEFT
    return OwnContinue.GAVE_UP if _GAVE_UP.search(said) else OwnContinue.CALLED_OFF
