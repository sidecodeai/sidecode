"""Amendment A80: which of Claude Code's commands an app is offered, and the line that runs one."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude.commands import COMPACT, line, offered
from rc_client.errors import RcError
from rc_client.models import Command

RECORDED: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures" / "claude" / "commands-2.1.358.json").read_text(
        encoding="utf-8"
    )
)["commands"]
# What a plugin and the person's own folder add; the recorded project has neither.
PLUGIN = {
    "name": "codex:review",
    "description": "(codex) Run a Codex review",
    "argumentHint": "",
    "aliases": ["review", "codex-review", "Not_One"],
}
PERSONAL = {
    "name": "release-notes",
    "description": "Draft release notes from the commits since the last tag (user)",
    "argumentHint": "",
    "source": "user",
    "descriptionEnding": " (user)",
}
# What an app has controls of its own for (rule 30), what is billed apart, and what only a terminal
# can show, all of which the CLI lists.
NEVER = {
    "clear",
    "model",
    "effort",
    "fast",
    "rename",
    "config",
    "output-style",
    "mcp",
    "agents",
    "ultrareview",
    "big-bets",
    "usage-credits",
    "extra-usage",
    "heapdump",
    "__remote-workflow",
}


def by_name(listed: list[Command]) -> dict[str, Command]:
    return {command.name: command for command in listed}


def refusal(listed: list[Command], name: str, argument: str | None) -> str:
    with pytest.raises(RcError) as caught:
        line(listed, name, argument)
    return caught.value.code


# ------------------------------------------------------------------ the list


def test_the_recorded_list_is_offered_without_what_the_apps_have_controls_for() -> None:
    names = [command.name for command in offered(RECORDED, in_terminal=False)]

    assert set(names) == {
        "probe-skill",
        "probe-cmd",
        "compact",
        "usage",
        "code-review",
        "context",
        "loop",
        "deep-research",
        "dataviz",
        "update-config",
        "verify",
        "debug",
        "simplify",
        "batch",
        "fewer-permission-prompts",
        "doctor",
        "claude-api",
        "run",
        "run-skill-generator",
        "init",
        "security-review",
    }
    assert set(names) < {row["name"] for row in RECORDED}
    assert {row["name"] for row in RECORDED} >= NEVER


def test_every_row_can_be_sent_as_the_protocol_writes_it() -> None:
    for command in offered([*RECORDED, PLUGIN, PERSONAL], in_terminal=False):
        row = command.to_dict()
        assert set(row) <= {"name", "aliases", "description", "argument", "group"}
        assert all(re.fullmatch(r"[a-z0-9][a-z0-9_:.-]*", name) for name in [row["name"]])
        assert 0 < len(row["description"]) <= 200
        assert "\n" not in row["description"]


def test_a_terminal_is_not_offered_what_it_would_show_there_only() -> None:
    attended = by_name(offered(RECORDED, in_terminal=True))
    assert by_name(offered(RECORDED, in_terminal=False)).keys() - attended.keys() == {
        "context",
        "usage",
    }


def test_where_a_command_comes_from_and_what_may_follow_it() -> None:
    listed = by_name(offered([*RECORDED, PLUGIN, PERSONAL], in_terminal=False))
    shown = {name: (command.group, command.argument) for name, command in listed.items()}

    assert shown["compact"] == ("Built-in", "instructions")
    assert shown["init"] == ("Built-in", None)
    assert shown["simplify"] == ("Built-in", "[<target>]")
    assert shown["deep-research"] == ("Workflows", "question")
    assert shown["probe-skill"] == ("Skills", "[what] [where]")
    # Neither says what it takes, and either may be given words.
    assert shown["release-notes"] == ("Personal", "arguments")
    assert shown["codex:review"] == ("Plugins", "arguments")
    assert listed["release-notes"].description == PERSONAL["description"].removesuffix(" (user)")
    assert listed["dataviz"].description == "Chart and dashboard design guidance"


def test_a_name_of_a_command_is_no_other_name_of_another() -> None:
    listed = by_name(
        offered([*RECORDED, PLUGIN, {**PERSONAL, "name": "codex-review"}], in_terminal=False)
    )
    assert listed["code-review"].to_dict()["aliases"] == ["review"]
    assert listed["codex:review"].aliases == ["review"]
    assert "aliases" not in listed["init"].to_dict()


def test_a_project_cannot_take_the_words_the_apps_answer() -> None:
    rows = [{**PERSONAL, "name": name} for name in ("status", "skills", "resume", "new", "name")]
    assert [command.name for command in offered([*rows, PERSONAL], in_terminal=False)] == [
        "release-notes"
    ]


def test_a_cli_that_says_nothing_still_compacts() -> None:
    assert offered([], in_terminal=True) == [COMPACT]
    assert offered([{"name": None}, {}], in_terminal=False) == [COMPACT]


# ------------------------------------------------------------------ the line


def test_a_command_is_the_line_the_person_would_type() -> None:
    listed = offered([*RECORDED, PLUGIN], in_terminal=False)
    assert line(listed, "init", None) == "/init"
    assert line(listed, "codex:review", "the last commit") == "/codex:review the last commit"
    assert line(listed, "code-review", "high src/ultra") == "/code-review high src/ultra"


def test_only_what_is_offered_becomes_one() -> None:
    listed = offered(RECORDED, in_terminal=False)
    assert refusal(listed, "dance", None) == "not_found"
    assert refusal(listed, "ultrareview", None) == "not_found"
    assert refusal(listed, "init", "now") == "bad_request"


@pytest.mark.parametrize(
    ("name", "argument"),
    [
        ("code-review", "ultra"),
        ("code-review", "--fix ULTRA 12"),
        ("loop", "1d /code-review ultra"),
        ("loop", "1d /review main\nultra"),
        ("loop", "1d /ultrareview"),
    ],
)
def test_a_review_billed_apart_is_not_started_from_here(name: str, argument: str) -> None:
    listed = offered(RECORDED, in_terminal=False)
    assert "ultra" not in str(by_name(listed)["code-review"].argument)
    assert refusal(listed, name, argument) == "bad_request"
