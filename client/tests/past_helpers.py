"""What the tests of the older sessions share: a hub, and files the agents could have left."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rc_client.agents.claude import runtime
from rc_client.models import AgentInfo
from rc_client.registry import Registry
from rc_client.sessions.hub import SessionHub
from rc_client.sessions.past import PastSessions

# 2026-06-01T00:00:00Z: long before any test runs, so the time of the clock is told apart.
JUNE = 1780272000000
MINUTE = 60_000
DEVICE = "c5efb1ec-2912-4619-90f7-93b5172fd712"
AGENTS = ("claude", "codex", "grok", "pi", "antigravity")


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat().replace("+00:00", "Z")


def infos(**changes: Any) -> list[AgentInfo]:
    fields = {"available": True, "version": "1", "capabilities": ["history", "past_sessions"]}
    return [AgentInfo(agent=agent, **{**fields, **changes}) for agent in AGENTS]


class Device:
    """A hub without a gateway: what it published, and the two requests."""

    def __init__(self, tmp_path: Path, agents: list[AgentInfo] | None = None) -> None:
        self.frames: list[dict[str, Any]] = []
        self.agents = agents if agents is not None else infos()
        self.registry = Registry(tmp_path / "state.sqlite3")
        self.hub = SessionHub(self.registry, self._publish, DEVICE, lambda: self.agents)
        self.past = PastSessions(self.hub)

    async def _publish(self, frame: dict[str, Any]) -> None:
        self.frames.append(frame)

    async def page(self, agent: str = "claude", **params: Any) -> dict[str, Any]:
        return await self.past.listing({"device_id": DEVICE, "agent": agent, **params})

    async def titles(self, agent: str = "claude", **params: Any) -> list[str]:
        return [row["title"] for row in (await self.page(agent, **params))["sessions"]]

    async def open(self, session_id: str, agent: str = "claude") -> dict[str, Any]:
        reply = await self.past.open(
            {"device_id": DEVICE, "agent": agent, "session_id": session_id}
        )
        session: dict[str, Any] = reply["session"]
        return session

    async def history(self, session_id: str) -> list[dict[str, Any]]:
        page = await self.hub.history({"session_id": session_id, "limit": 1000})
        events: list[dict[str, Any]] = page["events"]
        return events

    def said(self, kind: str) -> list[dict[str, Any]]:
        return [frame for frame in self.frames if frame["type"] == kind]


def written(path: Path, rows: list[dict[str, Any]], at: int) -> Path:
    """Append rows to a file, last written to at `at`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.utime(path, ns=(at * 1_000_000, at * 1_000_000))
    return path


def user(text: str, at: int = JUNE, uuid: str = "u1", **fields: Any) -> dict[str, Any]:
    message = {"role": "user", "content": text}
    return {"type": "user", "uuid": uuid, "timestamp": iso(at), "message": message, **fields}


def assistant(block: dict[str, Any], at: int, message_id: str = "m1") -> dict[str, Any]:
    message = {"id": message_id, "role": "assistant", "content": [block]}
    return {"type": "assistant", "uuid": message_id, "timestamp": iso(at), "message": message}


def text(words: str) -> dict[str, Any]:
    return {"type": "text", "text": words}


def transcript(
    session_id: str,
    rows: list[dict[str, Any]],
    *,
    at: int = JUNE,
    cwd: str = "/work/app",
    folder: str = "-work-app",
) -> Path:
    """One Claude Code transcript, every row with the directory and the branch it has there."""
    common = {"sessionId": session_id, "cwd": cwd, "gitBranch": "main"}
    path = runtime.PROJECTS_DIR / folder / f"{session_id}.jsonl"
    return written(path, [{**common, **row} for row in rows], at)
