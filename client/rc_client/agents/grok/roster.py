"""Who a Grok session's subagents are and how each is doing (amendment A76).

Grok says it as it happens, in three updates of the parent session:
`subagent_spawned`, `subagent_progress` and `subagent_finished`, each naming
the subagent by its `subagent_id`. Only that field has to be there; the others
are as Grok 1.0.122 sent them.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ...models import now_ms
from ..roster import Subagent, SubagentState, summary_of

SPAWNED = "subagent_spawned"
PROGRESS = "subagent_progress"
FINISHED = "subagent_finished"

# Words of a `status` that says a subagent was ended rather than ended by itself.
STOPPED = frozenset({"cancelled", "canceled", "killed", "interrupted", "aborted"})
FAILED = frozenset({"failed", "error", "errored"})
# A session that spawns for days keeps the latest.
MAX_KNOWN = 128


class GrokRoster:
    def __init__(self) -> None:
        self._known: dict[str, Subagent] = {}

    def update(self, kind: str, update: dict[str, Any]) -> dict[str, Any] | None:
        """Take one of the three updates; the list as it now stands."""
        ident = _text(update.get("subagent_id")) or _text(update.get("subagentId"))
        if ident:
            agent = self._known.get(ident) or self._new(ident)
            agent = replace(
                agent,
                name=agent.name or _text(update.get("subagent_type")),
                task=agent.task or _text(update.get("description")),
            )
            if kind == FINISHED:
                agent = replace(agent, state=_end(update), ended_at=now_ms())
            elif kind == SPAWNED or agent.state == "working":
                # A late word of progress wakes nobody who has finished.
                agent = replace(agent, state="working", ended_at=None)
            self._known[ident] = agent
        return summary_of(self._known.values())

    def _new(self, ident: str) -> Subagent:
        while len(self._known) >= MAX_KNOWN:
            self._known.pop(next(iter(self._known)))
        return Subagent(id=ident, name="", task="", state="working", started_at=now_ms())


def _end(update: dict[str, Any]) -> SubagentState:
    status = _text(update.get("status")).lower()
    if status in STOPPED:
        return "stopped"
    return "failed" if status in FAILED or update.get("error") else "done"


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
