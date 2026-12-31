"""A message that is a command's line, read as the apps read a draft (amendment A85)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rc_client.errors import RcError
from rc_client.models import Command
from rc_client.sessions import command_lines
from rc_client.sessions.command_lines import CommandLine

CASES = Path(__file__).resolve().parents[2] / "fixtures" / "interface" / "app-commands.json"
LISTED = [
    Command("compact", "Summarise", argument="instructions"),
    Command("context", "What fills the context"),
    Command("code-review", "Review", argument="effort", aliases=["review", "Check"]),
    Command("check", "Run the checks", argument="arguments"),
]


def sent_to_the_device() -> list[dict[str, Any]]:
    """The drafts an app sends on: the others open a control of its own, or nothing."""
    if not CASES.exists():
        return []
    cases = json.loads(CASES.read_text(encoding="utf-8"))["sends"]
    return [case for case in cases if case["goes"] in ("device", "message")]


def listed_in(case: dict[str, Any]) -> list[Command]:
    aliases = case.get("aliases", {})
    return [
        Command(name, name, argument="words", aliases=aliases.get(name, []))
        for name in case["device"]
    ]


@pytest.mark.parametrize("case", sent_to_the_device(), ids=lambda case: str(case["name"]))
def test_the_device_reads_a_line_as_the_apps_do(case: dict[str, Any]) -> None:
    line = command_lines.read(case["draft"])
    found = command_lines.offered("claude", listed_in(case), line) if line is not None else None
    runs = (case["runs"], case.get("argument")) if case["goes"] == "device" else None
    assert (None if found is None else (found.name, found.argument)) == runs


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("/compact", CommandLine("compact")),
        ("  /COMPACT \n", CommandLine("compact")),
        ("/compact\tkeep the plan", CommandLine("compact", "keep the plan")),
        ("/compact keep\nthe plan", CommandLine("compact", "keep\nthe plan")),
        ("/compact\nkeep the plan", None),
        ("/compact, please", None),
        ("/compact/keep", None),
        ("//compact", None),
        ("/ compact", None),
        ("compact", None),
        ("", None),
    ],
)
def test_a_line_is_a_slash_with_a_name_right_behind_it(text: str, line: CommandLine | None) -> None:
    assert command_lines.read(text) == line


def test_a_message_that_brings_files_is_no_line() -> None:
    params = {"text": "/status", "attachments": [{"name": "shot.png"}]}
    assert command_lines.in_message(params) is None
    assert command_lines.looking(params) is None
    assert command_lines.looking({"text": "/status"}) == CommandLine("status")
    assert command_lines.looking({"text": "/compact"}) is None


def test_a_name_is_found_before_another_name_for_something_else() -> None:
    assert command_lines.offered("claude", LISTED, CommandLine("check")) == CommandLine("check")
    review = command_lines.offered("claude", LISTED, CommandLine("review", "high"))
    assert review == CommandLine("code-review", "high", ("review", "Check"))
    assert command_lines.offered("claude", LISTED, CommandLine("deploy")) is None


def test_one_that_was_read_is_found_again_by_what_another_process_calls_it() -> None:
    """The person's own `/tidy` of a terminal, in a session the device runs, and back (A80)."""
    ours = [Command("user:tidy", "Tidy", argument="[file]", aliases=["tidy"])]
    there = [Command("tidy", "Tidy", argument="[file]")]
    held = command_lines.offered("claude", ours, CommandLine("tidy", "notes.md"))
    assert held == CommandLine("user:tidy", "notes.md", ("tidy",))
    assert command_lines.offered("claude", ours, held) == held
    assert command_lines.offered("claude", there, held) == CommandLine("tidy", "notes.md")


@pytest.mark.parametrize(
    ("agent", "line"),
    [
        ("claude", CommandLine("context", "of the last turn")),
        ("codex", CommandLine("context", "of the last turn")),
        # A cloud review, billed apart from the plan (A80).
        ("claude", CommandLine("code-review", "ultra")),
    ],
)
def test_what_is_known_not_to_run_is_refused(agent: str, line: CommandLine) -> None:
    with pytest.raises(RcError) as caught:
        command_lines.offered(agent, LISTED, line)
    assert caught.value.code == "bad_request"


@pytest.mark.parametrize("agent", ["pi", "grok", "antigravity"])
def test_words_go_with_a_command_whose_list_does_not_tell_of_them(agent: str) -> None:
    """Their lists give a skill no hint, and it takes words all the same."""
    line = CommandLine("context", "of the last turn")
    assert command_lines.offered(agent, LISTED, line) == line
