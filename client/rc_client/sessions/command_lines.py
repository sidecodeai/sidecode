"""A slash command sent as a message, whose text is its line: `/compact keep the plan` (A85).

`session.command` runs a command now. One that may have to wait its turn comes as a `session.send`
instead, and is an entry of the queue like any message until the agent is idle. An app reads a draft
by the same rule (`web/src/features/chat/commands.ts`): what is a command there has to be one here,
and every other text is words.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..agents.claude import commands as slash
from ..agents.command_report import echo
from ..errors import RcError
from ..ids import block_uuid
from ..models import Command
from . import own_commands
from .channel import SessionChannel

_LINE = re.compile(r"/([a-z0-9_:.-]+)(?:[ \t]+(.*))?", re.ASCII | re.IGNORECASE | re.DOTALL)
# The agents whose list tells of every command whether words may follow it. The lists of the others
# leave that out of commands that do take words: pi's of a skill, Grok's of some, Antigravity's of
# every one.
_TELLS_OF_WORDS = frozenset({"claude", "codex"})
UNLISTED = "Claude Code did not say which commands it has; try again in a moment"


@dataclass(frozen=True, slots=True)
class CommandLine:
    """The name of a command, the words behind it, and what else the command is called."""

    name: str
    argument: str | None = None
    aliases: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        """What the conversation shows of it, whatever stood between the two."""
        return f"/{self.name} {self.argument}" if self.argument else f"/{self.name}"


def read(text: str) -> CommandLine | None:
    """A text as a command's line, whether or not there is such a command; None for words."""
    found = _LINE.fullmatch(text.strip())
    if found is None:
        return None
    return CommandLine(found[1].lower(), (found[2] or "").strip() or None)


def in_message(params: Mapping[str, Any]) -> CommandLine | None:
    """The line a `session.send` may be; one that brings files is a message."""
    return None if params.get("attachments") else read(str(params.get("text") or ""))


def looking(params: Mapping[str, Any]) -> CommandLine | None:
    """The line of a `session.send` that may only look (A82), before there is a list to tell."""
    line = in_message(params)
    return line if line is not None and own_commands.may_only_look(line.name) else None


def find(listed: Sequence[Command], name: str) -> Command | None:
    """The command of this name, before one that is only also called so."""
    named = (command for command in listed if command.name.lower() == name)
    called = (command for command in listed if name in (one.lower() for one in command.aliases))
    return next(named, None) or next(called, None)


def offered(agent: str, listed: Sequence[Command], line: CommandLine) -> CommandLine | None:
    """The line by the name of the command of the session's it means; None where it is words.

    What is known already not to run is refused, so that nothing waits in the queue in vain. One
    read before is found by its other names as well: the person's own `/tidy` of a terminal is
    `/user:tidy` in a session the device runs (A80).
    """
    found = (find(listed, name) for name in (line.name, *line.aliases))
    command = next(filter(None, found), None)
    if command is None:
        return None
    if agent == "claude":
        slash.line(listed, command.name, line.argument)
    if line.argument and not command.argument and agent in _TELLS_OF_WORDS:
        raise takes_no_words(command)
    return CommandLine(command.name, line.argument, tuple(command.aliases))


def unlisted(listed: Sequence[Command]) -> bool:
    """Whether Claude Code has not told what it offers: then the list has a `/compact` of ours."""
    return slash.COMPACT in listed


def named(agent: str, listed: Sequence[Command], line: CommandLine) -> CommandLine:
    """The same for what is a command and no words: refused where the session has none of it."""
    found = offered(agent, listed, line)
    if found is not None:
        return found
    if unlisted(listed):
        raise RcError("conflict", UNLISTED)
    raise RcError("not_found", f"/{line.name} is not a command this session offers")


def takes_no_words(command: Command) -> RcError:
    return RcError("bad_request", f"/{command.name} takes no argument")


async def run(
    channel: SessionChannel, item: dict[str, Any], start: Callable[[], Awaitable[None]]
) -> None:
    """Run a held command whose turn has come. One that cannot run is drawn, with the reason."""
    since = channel.session.last_seq
    try:
        await start()
    except RcError as exc:
        said, _ = channel.registry.history(channel.session.session_id, after_seq=since)
        # pi's runner says why itself, below the command it has drawn.
        if not drawn(channel, item) or all(event["kind"] != "error" for event in said):
            await give_up(channel, item, exc)


async def give_up(channel: SessionChannel, item: dict[str, Any], reason: RcError) -> None:
    """Draw a held command that did not run, unless its agent has, and below it why."""
    if not drawn(channel, item):
        command: CommandLine = item["command"]
        await echo(channel, command.text, str(item["id"]))
    await channel.error(reason.message, code=reason.code)


def drawn(channel: SessionChannel, item: dict[str, Any]) -> bool:
    """Whether the conversation shows a held command already."""
    block_id = block_uuid(str(item["id"]))
    return channel.registry.block(channel.session.session_id, block_id) is not None
