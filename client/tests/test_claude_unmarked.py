"""Amendment A80: the commands of a Claude Code that does not mark its own."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from rc_client.agents.claude.commands import offered
from rc_client.agents.claude.unmarked import marked
from rc_client.models import Command
from rc_client.sessions import own_commands
from tests.test_claude_commands import NEVER, RECORDED, by_name

FIXTURES = Path(__file__).parent / "fixtures" / "claude"
OLDER: dict[str, Any] = json.loads((FIXTURES / "commands-2.1.259.json").read_text(encoding="utf-8"))
# What the same Claude Code offers of its own when it does say so.
OWN = {
    name
    for name, command in by_name(offered(RECORDED, in_terminal=False)).items()
    if command.group in ("Built-in", "Workflows")
}


def shown(where: str) -> dict[str, Command]:
    rows = [*OLDER["commands"], *OLDER[where]]
    return by_name(offered(rows, in_terminal=where == "terminal"))


def test_none_of_its_own_is_offered_that_was_not_looked_at() -> None:
    reported = {row["name"] for row in OLDER["commands"]}
    assert {"config", "mcp", "model", "heapdump", "__remote-workflow"} <= reported & NEVER
    for where in ("remote", "terminal"):
        listed = shown(where)
        assert not listed.keys() & NEVER
        own = {
            name for name, command in listed.items() if command.group in ("Built-in", "Workflows")
        }
        assert own <= OWN
        assert {"compact", "init", "code-review", "deep-research"} <= own


def test_whose_the_others_are_is_read_from_their_descriptions() -> None:
    remote, terminal = shown("remote"), shown("terminal")

    def told(command: Command) -> tuple[str | None, str | None, str]:
        return command.group, command.source, command.description

    assert told(remote["probe-skill"]) == ("Skills", "project", "A skill of the project")
    assert told(remote["probe-cmd"]) == ("Skills", "project", "A command of the project")
    assert remote["probe-cmd"].argument == "[file]"
    assert told(remote["user:ccg:go"]) == ("Personal", "user", "Go on")
    assert remote["user:ccg:go"].aliases == ["ccg:go"]
    assert told(terminal["ccg:go"]) == ("Personal", "user", "Go on")
    assert told(terminal["tidy:up"]) == ("Plugins", None, "Tidy up")
    assert terminal["deep-research"].group == "Workflows"
    assert not terminal["deep-research"].description.endswith("workflow)")


def test_a_name_of_its_own_that_is_not_offered_stands_for_nothing_else() -> None:
    rows = [*OLDER["commands"], {"name": "user:insights", "description": "(user) Mine"}]
    assert by_name(offered(rows, in_terminal=False))["user:insights"].aliases == []


def test_its_own_are_not_counted_among_the_skills() -> None:
    text = own_commands.skills_text(list(shown("remote").values()))
    assert text.splitlines()[0] == "4 skills"


def test_rows_that_say_whose_they_are_stay_as_they_are() -> None:
    assert marked(RECORDED) == RECORDED
    assert marked([{"name": "tidy", "source": "user"}]) == [{"name": "tidy", "source": "user"}]
