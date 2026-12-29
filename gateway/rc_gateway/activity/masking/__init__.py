"""Masking the secrets a line of a session's activity may carry (A73, PROTOCOL §4.4).

The line is drawn in a list that anyone near the screen can read, and it is made from a command, an
agent's own words or an error, any of which may hold a password or a key. Nobody can recognise every
secret, so the rules lean one way: what stands where a secret usually stands is masked, whatever it
looks like, and so is what looks like a key, wherever it stands. A word masked for nothing costs a
glance at the conversation, which shows everything.

A rule that takes the wrong word for the secret is worse than none, because the line then looks
masked: so none may take a word that only leads up to one, "to" or `<<<`.
"""

from __future__ import annotations

from . import commands, fields, keys, sentences
from .rule import MASK

__all__ = ["MASK", "mask_secrets"]

_RULES = (
    *commands.RULES,
    *fields.RULES,
    *sentences.RULES,
    *fields.ADDRESSES,
    *keys.RULES,
)


def mask_secrets(line: str) -> str:
    """``line``, one line of text, with what may be a secret replaced by `MASK`."""
    for rule in _RULES:
        line = rule(line)
    return line
