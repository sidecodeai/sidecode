"""How up to date a summary is, and why it may not be brought up to date now (A74)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .summary import Summary

#: The summary holds everything there was when the call looked.
CURRENT = "current"
#: New messages are being read and were not done in time.
UPDATING = "updating"
#: There are new messages that were not read now.
BEHIND = "behind"

#: Why a session is behind, and the first three why a project's overview is. Of both,
#: ``quota_exceeded`` (``board/policy.py``) is one more.
REFRESHED_RECENTLY = "refreshed_recently"
HOURLY_LIMIT = "hourly_limit"
MODEL_FAILED = "model_failed"
COMPUTER_OFFLINE = "computer_offline"
HISTORY_UNAVAILABLE = "history_unavailable"

# How a piece of work ended, for its log line, beside those reasons.
#: Its time, or the account's hour, was over before the model could be asked.
NOT_NOW = "not_now"
#: What it was for left meanwhile, its account was disabled, or the gateway stopped.
STOPPED = "stopped"
#: The provider ended the model's answer at its length, and what there is of it is no use.
CUT_OFF = "cut_off"

_ORDER = (CURRENT, UPDATING, BEHIND)


def worst(statuses: Iterable[str]) -> str:
    """The furthest behind of ``statuses``; ``current`` when there are none."""
    return max(statuses, key=_ORDER.index, default=CURRENT)


@dataclass(frozen=True)
class Held:
    """What keeps a session from being refreshed now, or a project from a new overview, and until
    when (ms) if that is known."""

    reason: str
    until: int | None = None


@dataclass(frozen=True)
class Standing:
    """How far the summary of one session goes, for a call that found the session at a `seq`."""

    summary: Summary | None
    #: When the summary was made, ms, or ``None`` while there is none.
    made_at: int | None
    status: str
    #: How much of the session's history the summary covers, of 100.
    read_percent: int
    #: Why the session is behind, and in how many seconds it need not be any more, if known.
    reason: str | None = None
    retry_after_seconds: int | None = None
