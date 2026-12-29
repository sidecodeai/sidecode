"""Map Claude tool names to the protocol's tool kinds and one-line titles."""

from __future__ import annotations

import os
from typing import Any

from ...attachments import is_session_file
from ..paths import within

_KIND_BY_TOOL = {
    "Bash": "shell",
    "BashOutput": "shell",
    "KillShell": "shell",
    "Read": "read",
    "NotebookRead": "read",
    "Edit": "edit",
    "MultiEdit": "edit",
    "NotebookEdit": "edit",
    "Write": "write",
    "Grep": "search",
    "Glob": "search",
    "WebFetch": "web",
    "WebSearch": "web",
    "Task": "subagent",
    "Agent": "subagent",
    "TodoWrite": "todo",
}


# What Claude Code tells a channel of a `Bash` call the model gave no `description`.
_NOT_DESCRIBED = "Run shell command"


def tool_kind(tool: str) -> str:
    if tool in _KIND_BY_TOOL:
        return _KIND_BY_TOOL[tool]
    if tool.startswith("mcp__"):
        return "mcp"
    return "other"


def tool_title(tool: str, tool_input: dict[str, Any], cwd: str | None = None) -> str:
    """A short human summary: the command line, path or query behind the call."""
    if tool in {"Bash", "BashOutput", "KillShell"}:
        command = str(tool_input.get("command") or tool_input.get("description") or "").strip()
        return command.splitlines()[0][:200] if command else tool
    if tool in {"Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "NotebookRead"}:
        path = str(tool_input.get("file_path") or tool_input.get("path") or "")
        return within(path, cwd) or tool
    if tool == "Grep":
        pattern = str(tool_input.get("pattern") or "")
        where = str(tool_input.get("path") or "")
        return f"{pattern} in {within(where, cwd)}" if where else pattern or tool
    if tool == "Glob":
        return str(tool_input.get("pattern") or tool)
    if tool == "WebFetch":
        return str(tool_input.get("url") or tool)
    if tool == "WebSearch":
        return str(tool_input.get("query") or tool)
    if tool in {"Task", "Agent"}:
        description = str(tool_input.get("description") or tool_input.get("prompt") or "")
        return description.splitlines()[0][:200] if description else tool
    if tool.startswith("mcp__"):
        return tool.split("__", 2)[-1]
    for key in ("description", "path", "file_path", "query", "pattern", "url"):
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return os.path.basename(value) if key.endswith("path") else value.splitlines()[0][:200]
    return tool


def described(tool: str, description: Any) -> Any:
    """What the model wrote a call is for, or None.

    Only a `Bash` call has it. Claude Code describes every other tool in words of its own, which say
    what the tool does and not why it is used now.
    """
    return description if tool == "Bash" and description != _NOT_DESCRIBED else None


def reads_session_file(session_id: str, tool: str, tool_input: dict[str, Any]) -> bool:
    """Whether the call only reads a file the device wrote for this session (A49).

    That is the agent opening an attachment its prompt named, which it is
    allowed without asking anybody.
    """
    return tool == "Read" and is_session_file(session_id, tool_input.get("file_path"))


def todos_from_input(tool_input: dict[str, Any]) -> list[dict[str, str]]:
    """Normalise a TodoWrite payload into the protocol's `todos.items`."""
    raw = tool_input.get("todos")
    if not isinstance(raw, list):
        return []
    items: list[dict[str, str]] = []
    for index, entry in enumerate(raw[:100]):
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("content") or entry.get("text") or entry.get("activeForm") or "")
        status = str(entry.get("status") or "pending")
        if status not in {"pending", "in_progress", "completed"}:
            status = "pending"
        items.append({"id": str(entry.get("id") or index), "text": text, "status": status})
    return items
