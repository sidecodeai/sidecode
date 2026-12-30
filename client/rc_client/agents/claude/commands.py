"""The slash commands a Claude Code session offers an app (A27, A80).

Claude Code reports its commands itself (`initialize.py`). What the person, the project or a plugin
added is offered whole. Of its own, only those named below are: the others are a setting or part of
the lifecycle, which the apps have controls for, open a panel only the terminal can show, keep house
for the CLI, or start work that is billed apart from the person's plan. A command it gains later is
therefore not offered before it has been looked at.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from ...errors import RcError
from ...models import Command
from ..roster import one_line
from . import personal
from .terminal_names import ONLY_IN_TERMINALS
from .unmarked import marked

BUILT_IN = "Built-in"
SKILLS = "Skills"
PERSONAL = "Personal"
PLUGINS = "Plugins"
WORKFLOWS = "Workflows"

# `Command.name` in `protocol/schema/objects.json`: an app could not send back any other.
NAME = re.compile(r"^[a-z0-9][a-z0-9_:.-]*$")
MAX_DESCRIPTION = 200
MAX_ARGUMENT = 80
# What follows a command that takes words and does not say which.
ANY_WORDS = "arguments"

# What may follow each of Claude Code's own commands that is offered: None for nothing, and an empty
# hint for whatever the CLI's own says.
_OFFERED: dict[str, str | None] = {
    "batch": "",
    "claude-api": ANY_WORDS,
    "code-review": "",
    "compact": "instructions",
    "context": None,
    "dataviz": ANY_WORDS,
    "debug": "",
    "deep-research": "question",
    "doctor": "",
    "fewer-permission-prompts": None,
    "init": None,
    "loop": "",
    "run": ANY_WORDS,
    "run-skill-generator": None,
    "security-review": None,
    "simplify": "",
    "update-config": ANY_WORDS,
    "usage": None,
    "verify": ANY_WORDS,
}
# In a terminal the first prints where the device cannot read it and the second opens a panel.
_NOT_IN_TERMINALS = frozenset({"context", "usage"})
# Words the apps answer themselves, whatever a project calls its commands (rule 30 of PROTOCOL.md).
_APPS_OWN = frozenset({"archive", "clear", "delete", "new", "rename", "resume", "skills", "status"})
_SETTINGS = frozenset({"effort", "fast", "model", "name", "permissions", "thinking"})
_TAKEN = _APPS_OWN | _SETTINGS
# How the CLI names the folder a skill or a command came from, and how `/skills` does (A82).
_SOURCES = {"project": "project", "user": "user", "synced": "claude.ai"}
# A cloud review, which costs money of its own, asked for outright or behind another command.
_BILLED_APART = re.compile(
    r"(?:^|\s)/(?:ultrareview\b|(?:code-)?review\s(?:.*\s)?ultra(?:\s|$))",
    re.IGNORECASE | re.DOTALL,
)

COMPACT = Command(
    "compact",
    "Summarise the conversation so far to free context",
    argument=_OFFERED["compact"],
    group=BUILT_IN,
)


def offered(rows: Sequence[Mapping[str, Any]], in_terminal: bool) -> list[Command]:
    """The commands an app is offered of those the CLI reports, in the CLI's order.

    `in_terminal` is a session somebody's terminal has. A CLI that reported none still compacts.
    """
    listed: dict[str, Command] = {}
    rows = marked(rows)
    for row in rows:
        command = _command(row)
        if command is None or (in_terminal and command.name in _NOT_IN_TERMINALS):
            continue
        listed.setdefault(command.name, command)
    for command in listed.values():
        # The name of one command wins over the other name of another.
        command.aliases = [alias for alias in command.aliases if alias not in listed]
    _add_short_names(listed, rows)
    return list(listed.values()) or [COMPACT]


def _add_short_names(listed: Mapping[str, Command], rows: Sequence[Mapping[str, Any]]) -> None:
    """Let each of the person's own be found by the name it has in a terminal (`personal.py`).

    Claude Code gives a skill that name itself, and a command none. A name that is taken there, by
    a command of its own whether it is offered or not, stands for nothing else here.
    """
    taken = _TAKEN | ONLY_IN_TERMINALS | listed.keys()
    for row in rows:
        if row.get("builtin"):
            taken |= {str(row.get("name") or ""), *_aliases(row)}
    for command in listed.values():
        taken |= {*command.aliases}
    for command in listed.values():
        short = command.name.removeprefix(personal.PREFIX)
        if not command.aliases and short not in taken and NAME.match(short):
            command.aliases = [short]


def line(listed: Sequence[Command], name: str, argument: str | None) -> str:
    """The line that runs a command, once it is one of those offered.

    A name Claude Code does not know goes to the model in a session of the device's, as a message
    that costs a turn; in a terminal the CLI itself says "Unknown command". So nothing but an
    offered name ever becomes one.
    """
    command = next((command for command in listed if command.name == name), None)
    if command is None:
        raise RcError("not_found", f"/{name} is not a command this session offers")
    if argument and not command.argument:
        raise RcError("bad_request", f"/{name} takes no argument")
    said = f"/{name} {argument}" if argument else f"/{name}"
    if _BILLED_APART.search(said):
        raise RcError("bad_request", "a cloud review is billed apart; start it on the computer")
    return said


def other_names(listed: Sequence[Command], name: str) -> list[str]:
    """What else an offered command is called. Claude Code may run it by one of these names.

    One whose head has a `name` of its own is completed, and recorded, by the name of its folder.
    """
    return next((command.aliases for command in listed if command.name == name), [])


def _command(row: Mapping[str, Any]) -> Command | None:
    name = str(row.get("name") or "")
    own = bool(row.get("builtin"))
    if not NAME.match(name) or name in _TAKEN or (own and name not in _OFFERED):
        return None
    source = _source(row, name, own)
    return Command(
        name,
        _description(row, name) or name,
        argument=_argument(row, name) if own else _hint(row) or ANY_WORDS,
        group=_group(source, own),
        aliases=_aliases(row),
        source=_SOURCES.get(source),
    )


def _source(row: Mapping[str, Any], name: str, own: bool) -> str:
    """Where a command comes from, in the CLI's own word; it has none for a plugin's.

    The person's own reach a session of the device's in a plugin (`personal.py`), and are theirs all
    the same.
    """
    told = str(row.get("source") or "")
    if told or own:
        return told
    return "user" if name.startswith(personal.PREFIX) else ""


def _argument(row: Mapping[str, Any], name: str) -> str | None:
    known = _OFFERED[name]
    return _hint(row) or None if known == "" else known


def _hint(row: Mapping[str, Any]) -> str:
    said = str(row.get("argumentHint") or "").replace("|ultra]", "]")
    return one_line(said, MAX_ARGUMENT)


def _description(row: Mapping[str, Any], name: str) -> str:
    """The text of the CLI's own menu, or the first line of the long one without its source.

    The source stands at its end, and a plugin's at its start: "(codex) Run a review" is
    `codex:review`.
    """
    menu = str(row.get("menuDescription") or "")
    if menu:
        return one_line(menu, MAX_DESCRIPTION)
    whole = str(row.get("description") or "").strip()
    whole = whole.removesuffix(str(row.get("descriptionEnding") or ""))
    whole = whole.removeprefix(f"({name.partition(':')[0]})").lstrip()
    return one_line(whole.partition("\n")[0], MAX_DESCRIPTION)


def _group(source: str, own: bool) -> str:
    if source == "workflow":
        return WORKFLOWS
    if own:
        return BUILT_IN
    if source == "user":
        return PERSONAL
    return SKILLS if source else PLUGINS


def _aliases(row: Mapping[str, Any]) -> list[str]:
    said = row.get("aliases")
    names = [str(alias) for alias in said] if isinstance(said, list) else []
    return [name for name in names if NAME.match(name) and name not in _TAKEN]
