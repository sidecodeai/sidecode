"""The one line of text an activity carries (A73, PROTOCOL §4.4).

A list draws the line at a glance and in the open, so it says what a step acts on and no more: a
file by its name, several by the first one's and their number, a web address by its host, a command
by its first line. Secrets are masked before the line is cut to length, since half a key is still a
key.
"""

from __future__ import annotations

import re
from re import Match

from .masking import mask_secrets
from .shell_call import bare_command

#: The longest line an app is sent, in characters, the `…` of a cut one included.
MAX_CHARS = 120
#: What is read of a long text to find its first line, and of a long line to make the short one.
_SCANNED = 4000
_LINE_READ = 1000

#: Terminal colours, control characters, and marks that turn or hide the text around them.
_UNPRINTABLE = re.compile(
    r"\x1b\[[0-9;?]*[ -/]*[@-~]"
    r"|[\x00-\x08\x0e-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ue000-\uf8ff\ufeff]"
)
#: An address in a line, up to a space, a quote or a character no address is written with.
_ADDRESS = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9+.-]{0,20})://"
    r"([^\s\"'<>`|\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]*)"
)
_HOST = re.compile(r"localhost(?::\d+)?|[\w-]+(?:\.[\w-]+)+(?::\d+)?|[\w-]+:\d+")
#: The folder a command changes to first. Every quote closes, so a word can be read in one way only.
_CHANGE_FOLDER = re.compile(r"""cd\s+(?:"[^"]*"|'[^']*'|\\.|[^\s"'\\;&|])+\s*(?:&&|;)\s*""")
#: How many more files there are than the one a title names: `src/App.tsx +3 more` (PROTOCOL §5.5).
_MORE_FILES = re.compile(r" \+[1-9]\d{0,5} more$")
_FILE_KINDS = frozenset({"read", "edit", "write"})

#: Markdown, a line at a time: fences, lines that only rule or underline, and what opens a block.
_FENCE = re.compile(r"`{3,}|~{3,}")
_RULE = re.compile(r"(?:[-*_=]\s*){2,}")
_BLOCK_MARKS = re.compile(r"(?:>\s?|#{1,6}\s+|[-*+•]\s+|\d{1,9}[.)]\s+|\[[ xX]\]\s+)+")
#: What Markdown takes as it stands: an escaped mark, and code.
_LITERAL = re.compile(r"\\([!-/:-@\[-`{-~])|(?<!`)(`+)(?!`)(.+?)(?<!`)\2(?!`)")
_SET_ASIDE = re.compile("\ue000(\\d+)\ue001")
_INLINE_MARKS = (
    (re.compile(r"!?\[([^\[\]]*)\]\([^()]*\)"), r"\1"),
    (re.compile(r"\[([^\[\]]+)\]\[[^\[\]]*\]"), r"\1"),
    (re.compile(r"<([a-z]+://[^>\s]+)>"), r"\1"),
    (re.compile(r"(\*\*|~~)(?=\S)(.+?)(?<=\S)\1"), r"\2"),
    # `__init__` is a name; two underscores are bold only around more than one word.
    (re.compile(r"(?<![A-Za-z0-9_])__(?=\S)([^_]*\s[^_]*)(?<=\S)__(?![A-Za-z0-9_])"), r"\1"),
    (re.compile(r"(?<![A-Za-z0-9*])\*(?=\S)([^*]+)(?<=\S)\*(?![A-Za-z0-9*])"), r"\1"),
    (re.compile(r"(?<![A-Za-z0-9_])_(?=\S)([^_]+)(?<=\S)_(?![A-Za-z0-9_])"), r"\1"),
)


def step_text(tool_kind: str, title: str) -> str:
    """What a tool call acts on, from the title the device gave it."""
    if tool_kind in _FILE_KINDS:
        return _files(title)
    line = _first_line(title)
    if tool_kind == "shell":
        # A backslash at the end only says that the command goes on below.
        line = _without_folder(bare_command(line).removesuffix("\\").rstrip())
    elif tool_kind == "search":
        line = _searched(line)
    return _finished(line)


def plain_text(text: str) -> str:
    """The first line of an approval's reason, a question or an error."""
    return _finished(_first_line(text))


def reply_text(text: str) -> str:
    """The first line an agent's reply says something in, without its Markdown. ``""`` if none."""
    fence = ""
    for raw in text[:_SCANNED].splitlines():
        line = _printable(raw)
        mark = _FENCE.match(line)
        if fence:
            if mark is not None and mark.group().startswith(fence):
                fence = ""
            continue
        if mark is not None:
            fence = mark.group()
            continue
        # A row of a table says little without the others, and a rule says nothing.
        if not line or line.startswith("|") or _RULE.fullmatch(line):
            continue
        said = _without_markdown(_shortened(line))
        if said:
            return _finished(said)
    return ""


# ---- what is left of each kind of line ----


def _without_folder(command: str) -> str:
    rest = command
    while (found := _CHANGE_FOLDER.match(rest)) is not None:
        rest = rest[found.end() :]
    return rest or command


def _files(title: str) -> str:
    """A file by its name. An app counts by the number of the others, so that is never cut."""
    line = _opening(title)
    counted = _MORE_FILES.search(line)
    more = counted.group() if counted is not None else ""
    name = _shortened(_file_name(line.removesuffix(more)))
    return _finished(name, MAX_CHARS - len(more)) + more


def _file_name(title: str) -> str:
    """The last part of a path. `4 files in tests/ and auth/` is a sentence, and stays whole."""
    name = title.rstrip("/").rpartition("/")[2]
    if name.startswith(" ") and not title.startswith(("/", "~")):
        return title
    return name.strip() or title


def _searched(title: str) -> str:
    """`pattern in path`, as some agents' titles have it: the path is a file like any other."""
    pattern, joined, place = title.rpartition(" in ")
    if not joined or "/" not in place or " " in place:
        return title
    return f"{pattern} in {_file_name(place)}"


def _without_markdown(line: str) -> str:
    """One line of Markdown as it reads, with the literal parts set aside while marks are taken."""
    literals: list[str] = []

    def set_aside(found: Match[str]) -> str:
        literals.append(found.group(1) or found.group(3).strip())
        return f"\ue000{len(literals) - 1}\ue001"

    opened = _BLOCK_MARKS.match(line)
    line = _LITERAL.sub(set_aside, line[opened.end() :] if opened is not None else line)
    for pattern, kept in _INLINE_MARKS:
        line = pattern.sub(kept, line)
    return _SET_ASIDE.sub(lambda found: literals[int(found.group(1))], line).strip()


# ---- what every line goes through ----


def _printable(line: str) -> str:
    return " ".join(_UNPRINTABLE.sub("", line).split())


def _first_line(text: str) -> str:
    return _shortened(_opening(text))


def _opening(text: str) -> str:
    """The first line that has anything on it, as long as it is."""
    for raw in text[:_SCANNED].splitlines():
        line = _printable(raw)
        if line:
            return line
    return ""


def _shortened(line: str) -> str:
    """Cut a very long line between two words, so that no secret is cut in two and missed."""
    if len(line) <= _LINE_READ:
        return line
    head = line[:_LINE_READ]
    return head.rpartition(" ")[0] or head


def _finished(line: str, room: int = MAX_CHARS) -> str:
    line = mask_secrets(_ADDRESS.sub(_host, line))
    return line if len(line) <= room else f"{line[: room - 1].rstrip()}…"


def _host(found: Match[str]) -> str:
    """The host of an address, with its port: no name, no password, no path and no query."""
    scheme, whole = found.groups()
    rest = whole.rstrip(").,;:!?]")
    host = _authority(rest)
    if "@" in rest and not _HOST.fullmatch(host):
        # A password may hold an `@` or a `/`, and what lies between them is no host.
        host = _authority(rest.rpartition("@")[2])
    return (host or _file_name(rest) or scheme) + whole[len(rest) :]


def _authority(address: str) -> str:
    return re.split(r"[/?#]", address, maxsplit=1)[0].rpartition("@")[2]
