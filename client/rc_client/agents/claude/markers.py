"""Rows Claude Code files as user turns that are not a prompt (amendment A32).

Four shapes reach a transcript with the `user` role although nobody typed
them as a message: the summary the CLI writes after compacting the context,
the marker it leaves when the person interrupts a turn, the record of a slash
command they typed, and whatever that command printed back. A mirror that
trusted the role published a page of summary as its owner's own words and
started a turn on an interruption, which then failed as a turn nobody ran.

`injected.py` decides whose words a row holds; this module decides whether a
row holds words at all, and what the turn should do about it. Every function
is pure and reads one row or its text, so the shapes can be tested straight
from a transcript.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

# The `system` row Claude Code writes where the context was compacted. It sits
# before the summary and carries the token counts, which is why it, and not the
# summary, is what the apps hear about.
COMPACT_BOUNDARY = "compact_boundary"

# What the CLI writes in place of the rest of a turn the person stopped. The
# second shape rides in the row that also carries the result of the tool it
# interrupted, so the text is matched, never the row.
_INTERRUPTIONS = frozenset(
    {
        "[Request interrupted by user]",
        "[Request interrupted by user for tool use]",
    }
)

# What a command's record opens with: its name, or for one the model answers, a
# skill's or a custom command's, the message the CLI shows for it.
_COMMAND_TAGS = ("<command-name>", "<command-message>")
# The `system` row of a command whose answer is for the person alone.
LOCAL_COMMAND = "local_command"
# The `system` row of a line the CLI itself puts into the conversation.
INFORMATIONAL = "informational"
_NAME = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)
_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)

# The commands that name a session. What they leave behind for the model is a
# note about the name, and nothing the model answers (A55).
_RENAMES = frozenset({"rename", "name"})

# The CLI's own reply to a typed command. `<local-command-caveat>` shares the
# prefix but is not output: it is an instruction to the model and stays hidden
# like the other tags a command leaves behind.
_OUTPUT = "<local-command-"
_CAVEAT = "<local-command-caveat>"
_COMPACT = re.compile(r"\s*/compact(?:\s|$)")
_ANSWER = re.compile(r"<local-command-(stdout|stderr)>(.*?)</local-command-\1>", re.DOTALL)
_STYLES = re.compile(r"\x1b\[[0-9;]*m")

# What the prompt's shell mode leaves: the command, and what that printed.
_SHELL_COMMAND = re.compile(r"\s*<bash-input>(.*)</bash-input>\s*", re.DOTALL)
_SHELL_OUTPUT = ("<bash-stdout>", "<bash-stderr>")


def is_compaction_summary(row: Mapping[str, Any]) -> bool:
    """Whether the row is the summary the CLI wrote after compacting.

    The CLI hides it from its own view (`isVisibleInTranscriptOnly`), and the
    boundary row before it already says what happened, so a reader gains
    nothing from a page of it in the person's own bubble.
    """
    return bool(row.get("isCompactSummary"))


def is_compact_boundary(row: Mapping[str, Any]) -> bool:
    """Whether the row marks where the context was compacted.

    Asked only of `system` rows; no other row type carries a `subtype`.
    """
    return row.get("subtype") == COMPACT_BOUNDARY


def is_interruption(text: str) -> bool:
    """Whether the text is the marker left where the person stopped a turn.

    It ends the turn rather than starting one, and it is never a block: the
    apps already show an interrupted turn as interrupted.
    """
    return text.strip() in _INTERRUPTIONS


def is_from_someone(row: Mapping[str, Any]) -> bool:
    """Whether the CLI says that a `user` row holds a prompt, and so is no record of its own.

    Older versions say it of none, and there a prompt that looks like a record is taken for one.
    """
    return bool(row.get("origin") or row.get("promptSource"))


def is_command_output(text: str) -> bool:
    """Whether the text is what the CLI printed in reply to a typed command.

    The reply is the end of what the command did, so it closes a turn the
    command's own row left open, and it carries terminal escapes no app can
    show, so it is never a block.
    """
    body = text.lstrip()
    return body.startswith(_OUTPUT) and not body.startswith(_CAVEAT)


def local_command(row: Mapping[str, Any]) -> str | None:
    """What a `system` row records of a command only the person hears of, or `None`.

    Claude Code files a command and its answer as two `user` rows when the model
    is to know of them, and as two of these when it is not: `/context`,
    `/rename`, a `/model` that kept what was set. Their text is the same.
    """
    if row.get("type") != "system" or row.get("subtype") != LOCAL_COMMAND or row.get("isMeta"):
        return None
    content = row.get("content")
    return content if isinstance(content, str) else None


def uncompacted(row: Mapping[str, Any]) -> tuple[str, str] | None:
    """Why a `/compact` compacted nothing, in the CLI's words behind the level of the notice.

    It failed or was blocked, or there was nothing to compact. `None` for any other row: a
    compaction that was done is answered in a `user` row. Asked only of `system` rows, as above.
    """
    run = row.get("commandRun")
    found = _ANSWER.search(local_command(row) or "")
    if found is None or not isinstance(run, Mapping) or run.get("command") != "compact":
        return None
    reason = _STYLES.sub("", found.group(2)).strip()
    return ("error" if found.group(1) == "stderr" else "info", reason) if reason else None


def is_compact(text: str) -> bool:
    """Whether the words are a `/compact`, which Claude Code 2.1.291 writes as it begins with one.

    They look like a prompt's there. Its record of the command, as of any other, comes at the end.
    """
    return _COMPACT.match(text) is not None


def compacted_nothing(words: Mapping[str, Any], row: Mapping[str, Any], text: str) -> bool:
    """Whether the `/compact` that was written with these words is over, and compacted nothing.

    That is so where the first row of its record has the parent the words have. It stands behind
    the summary otherwise.
    """
    return text.startswith(_CAVEAT) and row.get("parentUuid") == words.get("parentUuid")


def informational(row: Mapping[str, Any]) -> str | None:
    """A line the CLI put into the conversation in its own name, or `None`.

    Asked only of `system` rows, as above.
    """
    content = row.get("content")
    if row.get("subtype") != INFORMATIONAL or not isinstance(content, str):
        return None
    return content


def typed_command(text: str) -> str | None:
    """The slash command the person typed, as they typed it, or `None`.

    The CLI records a command as `<command-name>` with its argument in a tag of
    its own; `<command-message>` only repeats the name without its slash. What
    comes back is what the terminal shows — `/model haiku`, or `/compact` when
    the command took no argument.
    """
    body = text.lstrip()
    if not body.startswith(_COMMAND_TAGS):
        return None
    match = _NAME.search(body)
    name = match.group(1).strip() if match else ""
    if not name:
        return None
    found = _ARGS.search(body)
    args = found.group(1).strip() if found else ""
    return f"{name} {args}" if args else name


def shell_command(text: str) -> str | None:
    """The command the person ran in the prompt's shell mode, as they typed it, or `None`."""
    match = _SHELL_COMMAND.fullmatch(text)
    return f"! {match.group(1).strip()}" if match is not None else None


def is_shell_output(text: str) -> bool:
    """Whether the text is what a command of the shell mode printed, which nobody said."""
    return text.lstrip().startswith(_SHELL_OUTPUT)


def is_rename(text: str) -> bool:
    """Whether the text records a typed `/rename`, or its alias `/name`."""
    match = _NAME.search(text)
    return match is not None and match.group(1).strip().lstrip("/") in _RENAMES
