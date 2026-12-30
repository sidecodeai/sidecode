"""A row of an agent's file that is not of the shape its reader knows costs itself alone.

The files are the agents' own and nobody promises what a row of them holds: a version changes a
field, a crash leaves half a write behind, a person edits one. Whatever goes wrong with such a row,
the ones around it are the conversation, and the sessions beside it are the list.

A file can hold thousands of the same odd row and is read again at every opening, so the log names
each kind once. It says where to look and nothing the row holds: that is somebody's conversation.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from ..logging_setup import logger
from .base import Emit

log = logger("rc_client.odd_rows")

_PACKAGE = __name__.partition(".")[0] + "."
# What a row's type looks like; anything else in its place may be somebody's words.
_TYPE = re.compile(r"[\w./-]{1,40}")
# The kinds the log has named: the reader, the error and the line of ours it came from, of which
# there are no more than the code has.
_named: set[tuple[str, str, str]] = set()


def spared(read: Callable[[dict[str, Any]], list[Emit]], row: dict[str, Any]) -> list[Emit]:
    """What `read` makes of the row, and nothing where it cannot be read."""
    try:
        return read(row)
    except Exception as error:
        _name(read, row, error)
        return []


def _name(read: Callable[..., Any], row: dict[str, Any], error: Exception) -> None:
    """Log a kind of odd row the first time one is met."""
    reader = f"{read.__module__}.{read.__qualname__}".removeprefix(f"{_PACKAGE}agents.")
    kind = (reader, type(error).__name__, _place(error))
    if kind in _named:
        return
    _named.add(kind)
    # Grok's rows are JSON-RPC, which has a method instead.
    told = row.get("type", row.get("method"))
    known = isinstance(told, str) and _TYPE.fullmatch(told)
    log.error(
        "rows of an agent's file are left out; said once for each kind",
        reader=reader,
        row=told if known else f"no name ({type(told).__name__})",
        error=kind[1],
        place=kind[2],
    )


def _place(error: Exception) -> str:
    """The last line of this package's own that a failure went through."""
    place = ""
    step = error.__traceback__
    while step is not None:
        module = str(step.tb_frame.f_globals.get("__name__"))
        if module.startswith(_PACKAGE):
            place = f"{module.removeprefix(_PACKAGE)}:{step.tb_lineno}"
        step = step.tb_next
    return place
