"""The subagents of one session as the apps show them (amendment A76).

Each agent program tells of its subagents in its own way; what an app draws is
the same for all: a name, what it was asked to do, how it is doing, and since
when. The list is how things stand now, not a record: it travels on the session
and is never an event, so it is bounded, with those at work first.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

# `idle` is a teammate that has answered and waits for more; the other three have ended.
SubagentState = Literal["working", "idle", "done", "failed", "stopped"]

# How many a session tells of. Those at work go first, so they are the last to be left out.
MAX_ITEMS = 24
# A name and a task are one line each.
MAX_NAME = 60
MAX_TASK = 160


@dataclass(frozen=True, slots=True)
class Subagent:
    """One subagent; times in milliseconds since the epoch."""

    id: str
    name: str
    task: str
    state: SubagentState
    started_at: int | None = None
    # When it last stopped working; none while it works.
    ended_at: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": one_line(self.name, MAX_NAME),
            "task": one_line(self.task, MAX_TASK),
            "state": self.state,
            "started_at": self.started_at,
            "ended_at": None if self.state == "working" else self.ended_at,
        }


def summary_of(agents: Iterable[Subagent]) -> dict[str, Any] | None:
    """`Session.subagents`: how many work, and the list; none for a session that has none.

    Those at work stand in the order they began, so that a row keeps its place
    while it works, and the others with the last to stop first.
    """
    listed = list(agents)
    if not listed:
        return None
    working = sorted(
        (agent for agent in listed if agent.state == "working"),
        key=lambda agent: (agent.started_at or 0, agent.id),
    )
    rest = sorted(
        (agent for agent in listed if agent.state != "working"),
        key=lambda agent: (-(agent.ended_at or 0), agent.id),
    )
    return {
        "working": len(working),
        "items": [agent.to_dict() for agent in (*working, *rest)[:MAX_ITEMS]],
    }


def all_over(summary: dict[str, Any] | None) -> dict[str, Any] | None:
    """The same list once nobody runs the session: its subagents ran inside it."""
    if summary is None:
        return None
    over = {"working": "stopped", "idle": "done"}
    items = [{**item, "state": over.get(item["state"], item["state"])} for item in summary["items"]]
    return {"working": 0, "items": items}


def one_line(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"
