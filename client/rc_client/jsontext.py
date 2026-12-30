"""JSON from outside, read so that all of it can be written again.

JSON can spell half of a character: `"\\ud83d"` is the first half of an emoji that was cut in two,
which a program that cuts text by UTF-16 units leaves behind. Python reads it into a string that
nothing written as UTF-8 can hold: no frame, no file and no row of the registry. Whatever reads an
agent's files or output, or a frame, reads them with this, so a half is replaced where it comes in.
`whole` is for text that came another way.
"""

from __future__ import annotations

import json
import re
from typing import Any

# How half a character can stand in JSON: escaped, or as the three bytes UTF-8 forbids.
_HALF_IN_BYTES = re.compile(rb"\\u[dD][89a-fA-F]|\xed[\xa0-\xbf]")
_HALF_IN_TEXT = re.compile("\\\\u[dD][89a-fA-F]|[\ud800-\udfff]")


def whole(text: str) -> str:
    """The text with each half of a character replaced by U+FFFD, and two that meet joined."""
    if text.isascii():
        return text
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return text


def whole_value(value: Any) -> Any:
    """A JSON value with every text of it whole, the keys' included."""
    if isinstance(value, str):
        return whole(value)
    if isinstance(value, dict):
        return {whole_value(key): whole_value(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [whole_value(item) for item in value]
    return value


def loads(raw: str | bytes) -> Any:
    """`json.loads` with every text whole. What cannot be read is a `ValueError`, whatever it is."""
    try:
        value = json.loads(raw)
        halves = _HALF_IN_TEXT.search(raw) if isinstance(raw, str) else _HALF_IN_BYTES.search(raw)
        return whole_value(value) if halves else value
    except RecursionError as exc:
        raise ValueError("nested too deeply") from exc


def as_object(raw: str | bytes) -> dict[str, Any] | None:
    """One line, or one file, that should be an object; None when it is anything else."""
    if not raw.strip():
        return None
    try:
        value = loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
