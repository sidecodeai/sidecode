"""Claude Code going on by itself after a usage limit, as it says so itself (A63, PROTOCOL 7.2).

From 2.1.234 on it continues a turn the limit stopped, half a minute to a minute and a half after
the reset, which is when the device would send its own resume. It says so, and says when it will
not, in two kinds of record of its own: an `informational` row of the transcript, and the answer to
`/rate-limit-options`. The words are read only there, never in anybody's message.

Recorded with 2.1.358:

- The row that it is set to continue comes a few milliseconds before or after the one of the stop.
- Where a turn it began that way meets the limit again, it is set to continue once more and says
  nothing. The third time it stops, and says that before the row of the stop.
- A session the device runs through the SDK never continues by itself, and has no such row.
"""

from __future__ import annotations

import re
from enum import Enum


class OwnContinue(Enum):
    """What it says it does once the limit resets."""

    GOES_ON = "goes_on"
    WAITS = "waits"
    # It does not, and neither does the session: Claude Code ended, or moved it elsewhere.
    LEFT = "left"


_GOES_ON = re.compile(
    r"(?:usage limit\b.*|claude code will )\bcontinu(?:e|ing) (?:automatically|now)\b",
    re.IGNORECASE,
)
_CALLED_OFF = re.compile(r"(?:the )?automatic continue\b", re.IGNORECASE)
_LEFT = re.compile(r"\b(?:exited|moved to|to the cloud)\b", re.IGNORECASE)
# What an answer is wrapped in, and the styles of the terminal.
_DRESS = re.compile(r"<local-command-stdout>|\x1b\[[0-9;]*m")


def told(text: str) -> OwnContinue | None:
    """What one of its own records says of it, or None for any other."""
    said = _DRESS.sub("", text).strip()
    if _CALLED_OFF.match(said):
        return OwnContinue.LEFT if _LEFT.search(said) else OwnContinue.WAITS
    return OwnContinue.GOES_ON if _GOES_ON.match(said) else None
