"""How computers, agents and sessions read to a client (A71)."""

from __future__ import annotations

from typing import Any

from ...devices import DeviceRecord
from .text import iso, iso_seconds, line

Frame = dict[str, Any]

AGENT_NAMES = {
    "claude": "Claude Code",
    "codex": "Codex",
    "grok": "Grok Build",
    "pi": "pi",
    "antigravity": "Antigravity",
}
NEEDS_YOU = {"needs_approval": "approval", "needs_input": "question"}
TITLE_CHARS = 200
PATH_CHARS = 1024
LABEL_CHARS = 120


def computer_view(record: DeviceRecord, *, online: bool) -> Frame:
    return {
        "id": record.device_id,
        "name": line(record.name, LABEL_CHARS),
        "online": online,
        "last_seen": iso_seconds(record.last_seen),
        "platform": line(record.platform, LABEL_CHARS),
        "agents": [agent_view(agent) for agent in record.agents if isinstance(agent, dict)],
    }


def agent_view(agent: Frame) -> Frame:
    agent_id = line(agent.get("agent"), LABEL_CHARS)
    return {
        "id": agent_id,
        "name": AGENT_NAMES.get(agent_id, agent_id),
        "available": agent.get("available") is True,
        "models": labeled(agent.get("models")),
        "default_model": agent.get("default_model"),
        "permission_modes": labeled(agent.get("permission_modes")),
        "default_permission_mode": agent.get("default_permission_mode"),
        "efforts": labeled(agent.get("efforts")),
        "default_effort": agent.get("default_effort"),
        "capabilities": [item for item in agent.get("capabilities") or [] if isinstance(item, str)],
    }


def labeled(items: object) -> list[Frame]:
    if not isinstance(items, list):
        return []
    return [
        {"id": item.get("id"), "label": line(item.get("label") or item.get("id"), LABEL_CHARS)}
        for item in items
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    ]


def offered(items: object) -> set[str]:
    return {str(item["id"]) for item in labeled(items)}


def session_row(summary: Frame, computer_names: dict[str, str]) -> Frame:
    device_id = str(summary.get("device_id") or "")
    return {
        "id": summary.get("session_id"),
        "title": line(summary.get("title"), TITLE_CHARS),
        "computer_id": device_id,
        "computer_name": line(computer_names.get(device_id, ""), LABEL_CHARS),
        "agent": summary.get("agent"),
        "folder": line(summary.get("cwd"), PATH_CHARS),
        "state": summary.get("state"),
        "needs_you": NEEDS_YOU.get(str(summary.get("state"))),
        "updated_at": iso(summary.get("updated_at")),
        "archived": summary.get("archived") is True,
    }


def session_detail(summary: Frame, computer_names: dict[str, str]) -> Frame:
    """A session row with the settings a client may want before it sends."""
    return {
        **session_row(summary, computer_names),
        "model": summary.get("model"),
        "permission_mode": summary.get("permission_mode"),
        "effort": summary.get("effort"),
        "queued": summary.get("queued") or 0,
        "control": summary.get("control"),
    }
