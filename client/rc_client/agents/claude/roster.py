"""Who a Claude session's subagents are and how each is doing (amendment A76).

Beside every subagent's transcript the CLI writes `agent-<id>.meta.json`: the
`description` it was started with, a `name` where it has one, and the
`agentType` it was made from. That says who it is; the transcript's last row
says how it is doing, by the rule that keeps a session at work
(`subagents.py`), so the list and the session's state cannot disagree.

A teammate (`taskKind: "in_process_teammate"`) does not end when it has
answered: it waits for the next message, for as long as the team's own file
lists it as a member.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..roster import MAX_ITEMS, Subagent, SubagentState
from .subagents import (
    AGENT_PREFIX,
    SUBAGENT_GLOB,
    SUBAGENT_STALE_S,
    read_last_row,
    subagents_dir,
    transcript_ended,
)

TEAMMATE = "in_process_teammate"
# A first row carries the whole prompt; its time is read from no more than this.
HEAD_BYTES = 256 * 1024


@dataclass(frozen=True, slots=True)
class _Person:
    """What never changes about a subagent."""

    name: str
    task: str
    team: str | None
    started_at: int | None


@dataclass(slots=True)
class ClaudeRoster:
    """One session's subagents, read again only where a transcript has grown."""

    directory: Path
    stale_s: float = SUBAGENT_STALE_S
    _people: dict[str, _Person] = field(default_factory=dict, init=False)
    _rows: dict[str, tuple[float, int, dict[str, Any] | None]] = field(
        default_factory=dict, init=False
    )

    @classmethod
    def for_transcript(cls, transcript: str | Path) -> ClaudeRoster:
        return cls(directory=subagents_dir(transcript))

    def read(self) -> list[Subagent]:
        """The subagents last heard of, the latest `MAX_ITEMS` of them."""
        found: list[tuple[float, int, Path]] = []
        try:
            paths = list(self.directory.rglob(SUBAGENT_GLOB))
        except OSError:
            return []
        for path in paths:
            try:
                stat = path.stat()
            except OSError:
                continue
            found.append((stat.st_mtime, stat.st_size, path))
        latest = sorted(found, reverse=True)[:MAX_ITEMS]
        kept = {str(path) for _, _, path in latest}
        self._rows = {key: row for key, row in self._rows.items() if key in kept}
        self._people = {key: person for key, person in self._people.items() if key in kept}
        teams: dict[str, frozenset[str]] = {}
        return [self._agent(path, mtime, size, teams) for mtime, size, path in latest]

    def _agent(
        self, path: Path, mtime: float, size: int, teams: dict[str, frozenset[str]]
    ) -> Subagent:
        person = self._person(path)
        state = self._state(path, mtime, size)
        if state == "done" and person.team is not None:
            if person.team not in teams:
                teams[person.team] = self._members(person.team)
            if person.name in teams[person.team]:
                state = "idle"
        return Subagent(
            id=path.stem.removeprefix(AGENT_PREFIX),
            name=person.name,
            task=person.task,
            state=state,
            started_at=person.started_at,
            ended_at=int(mtime * 1000),
        )

    def _state(self, path: Path, mtime: float, size: int) -> SubagentState:
        key = str(path)
        known = self._rows.get(key)
        if known is None or known[:2] != (mtime, size):
            known = (mtime, size, read_last_row(path))
            self._rows[key] = known
        row = known[2]
        if not transcript_ended(row):
            return "stopped" if time.time() - mtime > self.stale_s else "working"
        if row is not None and row.get("isApiErrorMessage"):
            return "failed"
        return "stopped" if row is not None and row.get("type") == "user" else "done"

    def _person(self, path: Path) -> _Person:
        key = str(path)
        known = self._people.get(key)
        if known is not None:
            return known
        meta = _json_object(path.with_suffix(".meta.json"))
        kind = _text(meta.get("agentType"))
        person = _Person(
            name=_text(meta.get("name")) or kind,
            task=_text(meta.get("description")),
            team=_text(meta.get("teamName")) or None if meta.get("taskKind") == TEAMMATE else None,
            started_at=_first_time(path),
        )
        if meta and person.started_at is not None:
            # The two files are written one after the other: a half-told one is asked again.
            self._people[key] = person
        return person

    def _members(self, team: str) -> frozenset[str]:
        """The names a team's own file lists; none for a team that is gone.

        The CLI files teams beside `projects`, which holds
        `<project>/<session id>/subagents`.
        """
        if Path(team).name != team or len(self.directory.parents) < 4:
            return frozenset()
        config = self.directory.parents[3] / "teams" / team / "config.json"
        listed = _json_object(config).get("members")
        if not isinstance(listed, list):
            return frozenset()
        return frozenset(_text(member.get("name")) for member in listed if isinstance(member, dict))


def _first_time(path: Path) -> int | None:
    """The `timestamp` of a transcript's first row, in milliseconds."""
    try:
        with open(path, "rb") as handle:
            row = json.loads(handle.readline(HEAD_BYTES))
        stamp = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return int(stamp.timestamp() * 1000)


def _json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
