"""Reading the model's answer: one line the person could have typed, or nothing (A83).

The answer is untrusted. Whatever is not a short line of plain text that says something new is no
suggestion, and nothing in it can do more than stand in grey in an empty field until the person
takes it.
"""

from __future__ import annotations

from ..board.prompt import json_object
from .limits import TEXT_CHARS

#: What an agent's prompt gives a meaning of its own at the start of a line: a slash command, a
#: shell command that runs without an approval, a note to keep, a file, work in the background. A
#: suggestion is a message to the agent, never one of those.
_SIGNS = ("/", "!", "#", "@", "&")


class InvalidAnswer(Exception):
    """The model's answer is not one a suggestion can be made of."""


def read_answer(raw: str, *, last_message: str) -> str | None:
    """The suggested reply, ``None`` when the model has none, or ``InvalidAnswer``."""
    answer = json_object(raw)
    if answer is None or "reply" not in answer:
        raise InvalidAnswer
    reply = answer["reply"]
    if reply is None:
        return None
    if not isinstance(reply, str):
        raise InvalidAnswer
    text = reply.strip()
    if not text:
        return None
    if not _is_one_line(text) or text.startswith(_SIGNS) or _same(text, last_message):
        raise InvalidAnswer
    return text


def _is_one_line(text: str) -> bool:
    """Short and printable: a line break, a control character or one that turns the direction of
    the text around is neither."""
    return len(text) <= TEXT_CHARS and text.isprintable()


def _same(text: str, message: str) -> bool:
    return _words(text) == _words(message)


def _words(text: str) -> str:
    """The text without its case, its spaces and its punctuation, when anything is left of it."""
    words = "".join(char for char in text.casefold() if char.isalnum())
    return words or text.strip()
