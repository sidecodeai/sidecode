"""A row of an agent's file that is not of the shape its reader knows costs itself alone.

The files are the agents' own and nobody promises what a row of them holds: a version changes a
field, a crash leaves half a write behind, a person edits one. Whatever goes wrong with such a row,
the ones around it are the conversation, and the sessions beside it are the list.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..logging_setup import logger
from .base import Emit

log = logger("rc_client.odd_rows")


def spared(read: Callable[[dict[str, Any]], list[Emit]], row: dict[str, Any]) -> list[Emit]:
    """What `read` makes of the row, and nothing where it cannot be read."""
    try:
        return read(row)
    except Exception:
        log.exception("a row of an agent's file was left out")
        return []
