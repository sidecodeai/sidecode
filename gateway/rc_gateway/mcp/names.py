"""The name a person is shown for a client (A71)."""

from __future__ import annotations

import unicodedata

from .limits import CLIENT_NAME_CHARS


def display_name(value: object, *, fallback: str) -> str:
    """At most 80 characters of ``value`` on one line, with control and format characters
    stripped; ``fallback`` when nothing is left."""
    if not isinstance(value, str):
        return fallback
    kept = "".join(
        " " if char.isspace() else char
        for char in value
        if char.isspace() or not unicodedata.category(char).startswith("C")
    )
    name = " ".join(kept.split())[:CLIENT_NAME_CHARS].strip()
    return name or fallback
