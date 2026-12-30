"""Whether a terminal has a Codex thread open, for one the rollout mirror does not follow (A81).

A TUI with its own app-server writes the thread's rollout itself and holds the file open as long as
it is in the thread, however long nobody has said anything. That is also how the mirror tells the
threads it follows (`rollouts.WRITERS`); this is the same look for one that is too old for it.
"""

from __future__ import annotations

import asyncio

from ...procscan import file_writers
from ..holding import NOBODY, UNKNOWN, Holding
from . import rollouts


async def terminal_holding(thread_id: str, path: str | None) -> Holding:
    paths = [path] if path else await asyncio.to_thread(_rollouts_of, thread_id)
    if not paths:
        return NOBODY
    writers = await file_writers(rollouts.WRITERS)
    if not writers.complete:
        return UNKNOWN
    for each in paths:
        procs = writers.of(each)
        if procs:
            return Holding(True, each, procs[0] if len(procs) == 1 else None)
    return NOBODY


def _rollouts_of(thread_id: str) -> list[str]:
    return rollouts.rollout_paths({thread_id}).get(thread_id, [])
