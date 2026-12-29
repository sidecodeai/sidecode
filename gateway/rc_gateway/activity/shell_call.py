"""The command inside a call of a shell, which is how Codex titles what it runs (A73).

Codex hands every command to a shell and names the whole call, `/bin/zsh -lc 'npm test'`; what a
person would say it runs is the part in quotes. The web app reads it out of the conversation by the
same rules (`web/src/features/chat/cards/shellCommand.ts`), so a row of the list and the step it
speaks of call one command the same.

A title is only the first line of the call, and no more than 200 characters of it, so its quotes
need not close. In a session the device only watches there are none: Codex keeps such a command as a
list of words, and the device puts spaces between them.
"""

from __future__ import annotations

import re

#: A shell started for one command, as far as that command.
_SHELL_CALL = re.compile(r"(?:/[\w./-]*/)?(?:ba|z|da|k)?sh -l?c (?=\S)", re.ASCII)
#: One piece of a shell word: in single quotes, in double quotes with nothing in them a shell would
#: fill in, after a backslash, or bare. A quote that is still open at the end was cut there.
_PIECE = re.compile(
    r"""'([^']*)'?|"((?:[^"\\$`]|\\.)*)(?:"|\\?\Z)|\\([^\n])|([\w@%+=:,./-]+)""",
    re.ASCII | re.DOTALL,
)
#: What a backslash escapes between double quotes; one at the end of a line joins the lines.
_ESCAPED = re.compile(r"""\\([$`"\\])|\\\n""")
#: More words than one, and the first with nothing before it that a shell would read otherwise.
_WORDS = re.compile(r"""(?!["'\\$`])(?:[^\s"'\\]|\\.|"(?:[^"\\]|\\.)*"|'[^']*')+\s""", re.DOTALL)


def bare_command(command: str) -> str:
    """The command inside a call of a shell, or the text itself when it is not exactly that.

    What a shell would change on the way is shown as it came. ``""`` for a script that begins on the
    line after the title.
    """
    call = _SHELL_CALL.match(command)
    if call is None:
        return command
    rest = command[call.end() :]
    if rest in ("'", '"'):
        return ""
    if _WORDS.match(rest) is not None:
        return rest
    word = _one_word(rest)
    return command if word is None or not word.strip() else word


def _one_word(text: str) -> str | None:
    """The one word ``text`` spells in a shell's quoting. None when it is more than one."""
    word, at = "", 0
    while at < len(text):
        piece = _PIECE.match(text, at)
        if piece is None:
            return None
        single, double, escaped, bare = piece.groups()
        word += single or _ESCAPED.sub(r"\1", double or "") or escaped or bare or ""
        at = piece.end()
    return word
