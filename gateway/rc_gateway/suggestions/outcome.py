"""What `suggestion.get` is answered with: a text, or why there is none (A83, PROTOCOL 6.2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..board.wire import DEVICE_OFFLINE, HISTORY_UNAVAILABLE, MODEL_FAILED, OFF, RATE_LIMITED

__all__ = [
    "DEVICE_OFFLINE",
    "HISTORY_UNAVAILABLE",
    "MODEL_FAILED",
    "NONE",
    "NOT_WAITING",
    "OFF",
    "RATE_LIMITED",
    "Suggestion",
    "without",
]

#: Nothing is to be suggested here.
NONE = "none"
NOT_WAITING = "not_waiting"


@dataclass(frozen=True)
class Suggestion:
    text: str | None
    #: Why there is no text; one of the names above or of the policy's (``board/policy.py``).
    reason: str | None = None

    def view(self) -> dict[str, Any]:
        """``app_frames.json#/$defs/ResultSuggestionGet``."""
        return {"text": self.text, "reason": self.reason}


def without(reason: str) -> Suggestion:
    return Suggestion(None, reason)
