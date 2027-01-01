"""Who a Codex session's subagents are and how each is doing (amendment A76).

The parent's timeline names a subagent by its path, whose last part is what its
agent called it, and says when it starts and ends; an older Codex also gives
what it was asked and, in `agentsStates`, how each is. The subagent's own thread
adds a nickname and a role, which stand in where there is no path. None tells
everything, so what is learned from one is kept beside what the others say.
Whether the parent is still at work is `children.py`'s to say; this only draws
the list.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ....models import now_ms
from ...roster import Subagent, SubagentState, summary_of
from ..translate import item_type
from .children import child_states, state_word
from .threads import opened_at

# How Codex words an end. Whatever else it says of a child that has stopped is `done`.
ENDS: dict[str, SubagentState] = {
    "failed": "failed",
    "errored": "failed",
    "declined": "stopped",
    "cancelled": "stopped",
    "interrupted": "stopped",
    "aborted": "stopped",
    "shutdown": "stopped",
}
# A session that spawns for days keeps the latest.
MAX_KNOWN = 128


class CodexRoster:
    def __init__(self) -> None:
        self._known: dict[str, Subagent] = {}

    def introduce(self, child_id: str, thread: dict[str, Any]) -> None:
        """What a child's own thread says of it."""
        name = _named(thread, "agentNickname", "agent_nickname")
        role = _named(thread, "agentRole", "agent_role")
        agent = self._agent(child_id)
        self._known[child_id] = replace(
            agent,
            name=_last_part(_named(thread, "agentPath", "agent_path"))
            or agent.name
            or name
            or role,
            task=agent.task or _text(thread.get("preview")),
        )

    def activity(self, child_id: str, active: bool) -> None:
        """It started or stopped work. How it ended is known only where its parent said."""
        agent = self._agent(child_id)
        if active:
            self._known[child_id] = replace(agent, state="working", ended_at=None)
        elif agent.state == "working":
            self._known[child_id] = replace(agent, state="done", ended_at=now_ms())

    def item(self, item: dict[str, Any], completed: bool) -> None:
        """What one normalised item of the parent's timeline says of its children."""
        self._activity_row(item)
        working = child_states(item, completed)
        for child_id, active in working.items():
            self.activity(child_id, active)
        if item_type(item) != "collabAgentToolCall":
            return
        task = (
            _text(item.get("prompt")) if item.get("tool") in {"spawnAgent", "spawn_agent"} else ""
        )
        if task:
            for child_id in working:
                self._known[child_id] = replace(self._agent(child_id), task=task)
        states = item.get("agentsStates")
        for child_id, said in states.items() if isinstance(states, dict) else ():
            ended = ENDS.get(state_word(said))
            if ended is not None:
                self._known[child_id] = replace(self._agent(child_id), state=ended)

    def _activity_row(self, item: dict[str, Any]) -> None:
        child_id = _text(item.get("agentThreadId"))
        if item_type(item) != "subAgentActivity" or not child_id:
            return
        agent = self._agent(child_id)
        name = _last_part(_text(item.get("agentPath"))) or agent.name
        cut_short = agent.state == "working" and item.get("kind") == "interrupted"
        # Closing one that has answered is an interruption too, and takes nothing from it.
        self._known[child_id] = replace(
            agent,
            name=name,
            state="stopped" if cut_short else agent.state,
            ended_at=now_ms() if cut_short else agent.ended_at,
        )

    def let_go(self, working: frozenset[str]) -> None:
        """Those taken as gone for their silence, or with the turn that held them, have stopped."""
        for child_id, agent in self._known.items():
            if agent.state == "working" and child_id not in working:
                self._known[child_id] = replace(agent, state="stopped", ended_at=now_ms())

    def summary(self) -> dict[str, Any] | None:
        return summary_of(self._known.values())

    def agents(self) -> list[Subagent]:
        """All it knows, the earliest first, for the next client to go on from (A86)."""
        return list(self._known.values())

    def take_up(self, agents: list[Subagent]) -> None:
        self._known = {agent.id: agent for agent in agents}

    def _agent(self, child_id: str) -> Subagent:
        known = self._known.get(child_id)
        if known is not None:
            return known
        while len(self._known) >= MAX_KNOWN:
            self._known.pop(next(iter(self._known)))
        started = opened_at(child_id) or now_ms()
        agent = Subagent(id=child_id, name="", task="", state="done", started_at=started)
        self._known[child_id] = agent
        return agent


def _named(thread: dict[str, Any], *keys: str) -> str:
    """A word the thread says of itself, or that the `source` object it was given says."""
    for key in keys:
        found = _text(thread.get(key))
        if found:
            return found
    source = thread.get("source")
    while isinstance(source, dict):
        for key in keys:
            found = _text(source.get(key))
            if found:
                return found
        source = next((value for value in source.values() if isinstance(value, dict)), None)
    return ""


def _last_part(path: str) -> str:
    """`/root/review/tests` is called `tests`."""
    return path.rstrip("/").rpartition("/")[2]


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
