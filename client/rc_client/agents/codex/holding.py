"""Whether a terminal has a Codex thread open, for one the rollout mirror does not follow (A81).

A TUI with its own app-server writes the thread's rollout itself and holds the file open as long as
it is in the thread, however long nobody has said anything. That is also how the mirror tells the
threads it follows (`rollouts.WRITERS`); this is the same look for one that is too old for it, or
that the shared daemon lists without having it loaded.
"""

from __future__ import annotations

import os

from ...procscan import Proc, file_writers
from ...rounds import own_thread
from ..holding import NOBODY, THREAD, UNKNOWN, Holding
from . import rollouts

SERVER = "app-server"


async def terminal_holding(
    thread_id: str, path: str | None, *, beside_daemon: bool = False
) -> Holding:
    paths = [path] if path else await own_thread(THREAD, _rollouts_of, thread_id)
    if not paths:
        return NOBODY
    writers = await file_writers(rollouts.WRITERS)
    if not writers.complete:
        return UNKNOWN
    for each in paths:
        procs = writers.of(each)
        if beside_daemon:
            procs = in_terminals(procs)
        if procs:
            return Holding(True, each, procs[0] if len(procs) == 1 else None)
    return NOBODY


def in_terminals(procs: tuple[Proc, ...]) -> tuple[Proc, ...]:
    """The writers of a rollout that can be a terminal's when the shared daemon answers.

    The daemon writes the rollouts of its own threads. Whoever started it, it is not one of the
    device's processes, which are left out already.
    """
    return tuple(proc for proc in procs if not _is_a_server(proc))


def _is_a_server(proc: Proc) -> bool:
    """Whether a `codex` was started as an app-server.

    No TUI is without a terminal. On one the word has to be the program's own subcommand: macOS
    gives a command line without its quotes, so a prompt's words stand in it like any others.
    """
    words = proc.argv
    if SERVER not in words:
        return False
    if not proc.has_tty:
        return True
    at = words.index(SERVER)
    first = os.path.basename(words[at - 1]) in rollouts.WRITERS
    return first and all(word.startswith("-") for word in words[at + 1 : at + 2])


def _rollouts_of(thread_id: str) -> list[str]:
    return rollouts.rollout_paths({thread_id}).get(thread_id, [])
