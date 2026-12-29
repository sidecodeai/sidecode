"""What the rules are made of: the mask, a word as a shell reads it, and the names secrets go by.

The text comes from a device, so no pattern may take long on any of it. `WORD` only ever ends a
pattern: with more behind it, one word could be split in a great many ways.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from re import Match

MASK = "•••"

Rule = Callable[[str], str]
Replacement = str | Callable[[Match[str]], str]

#: Chinese and Japanese put no space after a value, so their characters end one, and so do curly
#: quotes: a part of a character class.
WIDE = r"\u2018-\u201f\u3000-\u30ff\u3400-\u9fff\uff00-\uffef"
#: One shell word: bare and quoted pieces run together, as a shell reads them, or what stands
#: between the quotes of an outer word, `\"a b\"`, or between backticks. A quote that never closes,
#: because the command goes on below or was cut, runs to the end of the line.
WORD = (
    r"""(?:\\"(?:[^"\\]|\\[^"])*(?:\\")?|`[^`]+`"""
    rf"""|(?:"(?:[^"\\]|\\.)*"?|'[^']*'?|\\.|[$<]\([^)]*\)?|[^\s"'\\{WIDE}])+)"""
)
#: A word that can be a value. An operator cannot: `--token < file`, `--auth && ls`.
VALUE = rf"(?![|;&>)]|<(?!\()){WORD}"

#: What the name of a secret contains, whatever surrounds it: `db_password`, `authToken`, `DB_PASS`.
NAMES = (
    r"(?:pass(?:word|wd|phrase|code)|(?<!by)(?<!com)pass(?![a-z])|pwd|secret|token|credential"
    r"|cookie|signature|authorization"
    r"|(?:api|access|auth|private|signing|encryption|account|master)[_-]?key)"
)
#: Words that name a secret only when they stand alone: `key` does, `keyboard` does not.
WORDS = r"(?:pass|pw|key|auth|otp|pin|bearer|session(?:[_-]?id)?|sid|csrf|jwt)"

_ONLY_LETTERS = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*[.,;:!?)]*")


def compiled(pattern: str, *, any_case: bool = False) -> re.Pattern[str]:
    # ASCII: Chinese runs straight on from a key, and its characters are letters to `\w` and `\b`.
    return re.compile(pattern, re.ASCII | (re.IGNORECASE if any_case else 0))


def rule(pattern: str, replacement: Replacement = rf"\1{MASK}", *, any_case: bool = False) -> Rule:
    return partial(compiled(pattern, any_case=any_case).sub, replacement)


def unless_a_word(found: Match[str]) -> str:
    """The second group masked, unless it is a word of a sentence or no word at all."""
    before, value = found.groups()
    if _ONLY_LETTERS.fullmatch(value) or not any(map(str.isalnum, value)):
        return found.group()
    return f"{before}{MASK}"
