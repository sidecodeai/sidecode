"""The subagents a Codex thread spawned, and whether any of them is working.

Codex runs a subagent in a thread of its own, announced like every other thread
and naming its parent. Such a thread is never a session here (A18), but a
parent is working while any child of its own is, so the device follows the
children: their own turns when the daemon sends them, and the two item shapes a
parent's timeline gives for them when it does not.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from ..translate import item_type

# What an `agentsStates` entry says, in lower case, about a child that has stopped working.
# Everything else — `in_progress`, `running`, and any word a later Codex adds — is work.
FINISHED = frozenset(
    {
        "completed",
        "failed",
        "errored",
        "declined",
        "cancelled",
        "closed",
        "shutdown",
        "notfound",
        "interrupted",
        "aborted",
    }
)
# What the `kind` of an activity row says of the child it names: whether it works from then on.
ACTIVITY = {"started": True, "completed": False, "interrupted": False}
# The call that closes a child, as Codex has spelled it over time.
CLOSING_TOOLS = frozenset({"close_agent", "closeAgent"})
# A child that has said nothing for this long is taken as gone, so a subagent
# killed mid-turn cannot hold its parent's turn open for the rest of the day.
CHILD_STALE_S = 1800.0
# Children remembered per device, so a notification for one reaches its parent.
# Every one of them is a subagent of a session on this machine.
CHILD_THREADS = 256


def child_states(item: dict[str, Any], completed: bool) -> dict[str, bool]:
    """`child thread id -> still working`, read from one normalised thread item.

    Two item shapes name a subagent. The tool call the parent made carries
    `agentsStates`, which is the daemon's own answer for every agent it holds
    and therefore outranks everything else; the threads it addresses without a
    state of their own are working unless the call was the one that closes
    them. The activity row a subagent's work produces names one thread, and its
    `kind` says what happened to that one: the row itself completes as soon as
    it is written, so a `started` one is work until a later row ends it. Only a
    row without a kind, from an older Codex, is read by its own completion.
    """
    kind = item_type(item)
    if kind == "subAgentActivity":
        return _activity(item, completed)
    if kind != "collabAgentToolCall":
        return {}
    found: dict[str, bool] = {}
    closing = str(item.get("tool") or "") in CLOSING_TOOLS
    for child in _receivers(item.get("receiverThreadIds")):
        found[child] = not closing
    found.update(_states(item.get("agentsStates")))
    return found


def started_child(params: dict[str, Any]) -> str | None:
    """The subagent an item notification says its thread has just started, if it does."""
    item = params.get("item")
    if not isinstance(item, dict) or item_type(item) != "subAgentActivity":
        return None
    return (_text(item.get("agentThreadId")) or None) if item.get("kind") == "started" else None


def _activity(item: dict[str, Any], completed: bool) -> dict[str, bool]:
    child = _text(item.get("agentThreadId"))
    if not child:
        return {}
    happened = _text(item.get("kind"))
    if not happened:
        return {child: not completed}
    if happened in ACTIVITY:
        return {child: ACTIVITY[happened]}
    # A message to it may set it to work or not; its own thread says which.
    return {}


def _states(value: Any) -> dict[str, bool]:
    """Read `agentsStates` as a map or as the list of entries it may also be."""
    entries: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        entries = [(str(key), state) for key, state in value.items()]
    elif isinstance(value, list):
        entries = [(_child_of(entry), entry) for entry in value if isinstance(entry, dict)]
    found: dict[str, bool] = {}
    for child, state in entries:
        if child:
            found[child] = state_word(state) not in FINISHED
    return found


def _child_of(entry: dict[str, Any]) -> str:
    agent = entry.get("agent")
    if isinstance(agent, dict):
        return _text(agent.get("threadId")) or _text(agent.get("thread_id"))
    return _text(entry.get("threadId")) or _text(entry.get("agentThreadId"))


def state_word(state: Any) -> str:
    """The state itself, whether Codex sent the word or an object around it."""
    if isinstance(state, dict):
        for key in ("status", "state", "type"):
            found = _text(state.get(key))
            if found:
                return found.lower()
        return ""
    return _text(state).lower()


def _receivers(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and item]


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


@dataclass(slots=True)
class HeldTurn:
    """A parent turn that ended while the subagents it started were still working.

    Working means all of it: the turn is not over, so none of what its end
    would carry is published until the last child has finished.
    """

    stop_reason: str
    usage: dict[str, Any] = field(default_factory=dict)
    limit: Any = None


class ChildWatch:
    """The children of one session that are still working."""

    def __init__(self, stale_after: float | None = None) -> None:
        self._stale_after = CHILD_STALE_S if stale_after is None else stale_after
        self._seen: dict[str, float] = {}

    @property
    def working(self) -> bool:
        """Whether any child is still at work, silence longer than the bound aside."""
        self._drop_stale()
        return bool(self._seen)

    @property
    def count(self) -> int:
        return len(self._seen)

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(self._seen)

    def note(self, child_id: str, active: bool) -> bool:
        """Record one child's state; True when that was the last one working."""
        if active:
            self._seen[child_id] = time.monotonic()
            return False
        was_working = bool(self._seen)
        self._seen.pop(child_id, None)
        self._drop_stale()
        return was_working and not self._seen

    def forget(self) -> None:
        self._seen.clear()

    def ages(self) -> dict[str, float]:
        """How many seconds ago each was last heard at work, for the next client (A86)."""
        now = time.monotonic()
        return {child_id: now - seen for child_id, seen in self._seen.items()}

    def take_up(self, ages: dict[str, float]) -> None:
        """Watch those the last client did; the time without one is no silence of theirs."""
        now = time.monotonic()
        self._seen = {child_id: now - age for child_id, age in ages.items()}

    def _drop_stale(self) -> None:
        cutoff = time.monotonic() - self._stale_after
        for child_id in [child for child, seen in self._seen.items() if seen < cutoff]:
            del self._seen[child_id]


class ChildIndex:
    """`child thread id -> the session that spawned it`, newest kept."""

    def __init__(self, limit: int = CHILD_THREADS) -> None:
        self._limit = limit
        self._parents: dict[str, str] = {}

    def remember(self, child_id: str, parent_id: str) -> None:
        self._parents.pop(child_id, None)
        self._parents[child_id] = parent_id
        while len(self._parents) > self._limit:
            self._parents.pop(next(iter(self._parents)))

    def parent(self, child_id: str) -> str | None:
        return self._parents.get(child_id)

    def forget(self, child_id: str) -> None:
        self._parents.pop(child_id, None)

    def __contains__(self, child_id: object) -> bool:
        return child_id in self._parents
