"""A83: the model reads what the permission page names, and nothing else a conversation holds."""

from __future__ import annotations

from typing import Any

import pytest

from rc_gateway.board.window import AGENT_CHARS, untrusted
from rc_gateway.suggestions.lines import told

from ..board.fakes import Event, block, person, reply, tool

#: What stands in everything the page does not name.
SECRET = "Bearer s3cr3t"


def event(kind: str, **fields: Any) -> Event:
    return {"seq": 1, "ts": 1, "kind": kind, "block_id": block(), **fields}


def line(of: Event) -> str | None:
    return told(of, said=lambda text: untrusted(text, AGENT_CHARS), plan=True)


@pytest.mark.parametrize(
    ("of", "expected"),
    [
        (person(1, "Fix <b>it</b>"), "USER: Fix \u2039b\u203ait\u2039/b\u203a"),
        (
            person(1, "Look", "terminal", attachments=[{"name": SECRET}]),
            "USER (+1 attachments): Look",
        ),
        (reply(1, "Fixed. Commit it?"), "AGENT: Fixed. Commit it?"),
        (event("error", message="usage limit reached"), "ERROR: usage limit reached"),
        (tool(1, "pytest -q", "failed"), "TOOL failed: Bash"),
        (
            tool(1, "create", tool="mcp__linear__create_issue"),
            "TOOL succeeded: mcp__linear__create_issue",
        ),
        (tool(1, "create", tool="linear.create_issue"), "TOOL succeeded: linear.create_issue"),
    ],
)
def test_what_the_page_names_is_told(of: Event, expected: str) -> None:
    assert line(of) == expected


def test_a_command_is_never_told() -> None:
    command = f"curl -H 'Authorization: {SECRET}' https://example.com"
    ran = tool(1, command, input={"command": command}, output=SECRET, summary=SECRET)
    assert line(ran) == "TOOL succeeded: Bash"


@pytest.mark.parametrize(
    "name",
    [f"curl -H 'Authorization: {SECRET}'", "KEY=s3cr3t", "./deploy", "s\u200b", "x" * 65, "", None],
)
def test_a_tool_without_a_name_is_told_by_its_kind(name: str | None) -> None:
    """An agent that names no tool has its title in the name's place."""
    assert line(tool(1, SECRET, tool=name)) == "TOOL succeeded: shell"


@pytest.mark.parametrize(
    "of",
    [
        event("approval", tool="Bash", title=SECRET, status="approved", reason=SECRET),
        event("question", questions=[{"prompt": SECRET}], status="answered"),
        event("todos", items=[{"text": SECRET, "status": "pending"}]),
        event("thinking", text=SECRET, done=True),
        event("notice", text=SECRET, message=SECRET),
        event("turn_completed", stop_reason="interrupted"),
        event("a kind of another day", text=SECRET, title=SECRET),
        person(1, SECRET, "agent"),
        person(1, SECRET, "resume"),
        reply(1, SECRET, done=False),
    ],
    ids=lambda of: f"{of['kind']} {of.get('source', '')}".strip(),
)
def test_nothing_else_is_told(of: Event) -> None:
    assert line(of) is None
