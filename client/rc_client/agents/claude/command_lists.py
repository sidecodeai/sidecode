"""The commands Claude Code reports for a directory, where no process of the device's can say (A80).

A session the device runs is asked itself (`adapter.py`). For one in a terminal, and for one with no
process, a Claude Code is started in the session's directory for the question alone, since the
skills and commands of a project go by the directory.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ...logging_setup import logger
from . import initialize

log = logger("rc_client.claude.commands")

# What a `claude` somebody starts in a terminal reads.
TERMINAL_SOURCES = ("user", "project", "local")
# An app asks again each time a conversation is opened; a skill written meanwhile shows this late.
KEPT_S = 120.0
# A CLI that was too slow once may answer the next time, and until then there is only `/compact`.
FAILED_KEPT_S = 10.0
MAX_KEPT = 32

_Key = tuple[str, str, tuple[str, ...], str | None]


@dataclass(slots=True)
class _Kept:
    until: float = 0.0
    rows: list[dict[str, Any]] = field(default_factory=list)
    # Two apps asking at once start one CLI.
    asking: asyncio.Lock = field(default_factory=asyncio.Lock)


_kept: dict[_Key, _Kept] = {}


async def reported(
    binary: str, folder: str, sources: Sequence[str], plugin: str | None = None
) -> list[dict[str, Any]]:
    """What the CLI lists in `folder`; what it last listed there, or nothing, when it does not."""
    # The real path: an update puts the CLI under a path of its own.
    kept = _keep((os.path.realpath(binary), folder, tuple(sources), plugin))
    async with kept.asking:
        if time.monotonic() >= kept.until:
            keep = KEPT_S
            try:
                kept.rows = await _ask(binary, folder, sources, plugin)
            except (OSError, TimeoutError, ValueError) as exc:
                log.warning("claude did not list its commands", error=type(exc).__name__)
                keep = FAILED_KEPT_S
            kept.until = time.monotonic() + keep
        return kept.rows


async def _ask(
    binary: str, folder: str, sources: Sequence[str], plugin: str | None
) -> list[dict[str, Any]]:
    try:
        told = await initialize.ask(binary, folder, sources, plugin)
    except ValueError:
        if plugin is None:
            raise
        # It takes no such plugin, and a session is then started without it (`adapter.py`).
        told = await initialize.ask(binary, folder, sources)
    return initialize.rows(told, "commands")


def _keep(key: _Key) -> _Kept:
    """The entry for `key`, made the last one to be let go."""
    kept = _kept.pop(key, None) or _Kept()
    _kept[key] = kept
    while len(_kept) > MAX_KEPT:
        del _kept[next(iter(_kept))]
    return kept
