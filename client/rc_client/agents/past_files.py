"""Pages of the sessions an agent keeps as one file each (A81).

Asking the file system when each was written costs little, and opening them does not: the files are
put in order first, and only as many are read as the page needs. A search reads more, so what a file
said is remembered until the file changes. All of it runs on a worker thread.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..jsontext import as_object
from ..logging_setup import logger
from ..tailing import FileTail, lines
from .past import PAGE_TIME, PastPage, PastQuery, PastSession, marker

log = logger("rc_client.past_files")

# How much of a session's end is read when it is opened: what the mirror gives of a new one.
HISTORY_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True, slots=True, order=True)
class SessionFile:
    """One session's file, in the order the pages go by."""

    written_ns: int
    # Tells two files of one moment apart, and stands in a cursor, so it is never a path.
    name: str
    path: str = field(compare=False)
    size: int = field(compare=False)

    @property
    def updated_at(self) -> int:
        return self.written_ns // 1_000_000


# What one file says of its session; None for one that is no session of the person's.
Describe = Callable[[SessionFile], PastSession | None]


def session_file(path: Path, name: str) -> SessionFile | None:
    """The file as the pages order it, or None when it is gone or has nothing in it."""
    try:
        stat = path.stat()
    except OSError:
        return None
    if stat.st_size == 0:
        return None
    return SessionFile(stat.st_mtime_ns, name, str(path), stat.st_size)


class SessionFiles:
    """The pages of one agent's files, and what each file was found to say."""

    def __init__(self, describe: Describe) -> None:
        self._describe = describe
        self._lock = threading.Lock()
        # By path, with the time and the size the file had when it was read.
        self._said: dict[str, tuple[int, int, PastSession | None]] = {}

    def page(self, files: Iterable[SessionFile | None], query: PastQuery) -> PastPage:
        """The next `query.limit` sessions; fewer when `PAGE_TIME` is over before they are found."""
        after = marker(query.after)
        here = sorted((file for file in files if file is not None), reverse=True)
        self._forget_all_but(here)
        waiting = [file for file in here if after is None or (file.written_ns, file.name) < after]
        until = time.monotonic() + PAGE_TIME
        found: dict[str, PastSession] = {}
        last: list[Any] | None = None
        for file in waiting:
            if len(found) == query.limit or (last is not None and time.monotonic() >= until):
                return PastPage(list(found.values()), last)
            last = [file.written_ns, file.name]
            said = self.read(file)
            taken = query.pick(said) if said is not None else None
            if taken is not None:
                # A session in two files is where it was written last.
                found.setdefault(taken.session_id, taken)
        return PastPage(list(found.values()))

    def read(self, file: SessionFile) -> PastSession | None:
        """What a file says, read again only when it was written to."""
        with self._lock:
            known = self._said.get(file.path)
        if known is not None and known[:2] == (file.written_ns, file.size):
            return known[2]
        said = self._described(file)
        with self._lock:
            self._said[file.path] = (file.written_ns, file.size, said)
        return said

    def _described(self, file: SessionFile) -> PastSession | None:
        """A file nobody can make anything of costs its own session, and not the page."""
        try:
            return self._describe(file)
        except Exception:
            log.exception("a session's file was left out of the older ones")
            return None

    def _forget_all_but(self, files: list[SessionFile]) -> None:
        paths = {file.path for file in files}
        with self._lock:
            self._said = {path: said for path, said in self._said.items() if path in paths}


def head_rows(path: str, limit: int) -> Iterator[dict[str, Any]]:
    """The JSON rows a file opens with, until `limit` bytes of it have been read."""
    try:
        with open(path, "rb") as handle:
            for at, line in lines(handle):
                row = as_object(line)
                if row is not None:
                    yield row
                if at + len(line) >= limit:
                    return
    except OSError:
        return


def tail_rows(path: str, limit: int) -> list[dict[str, Any]]:
    """The JSON rows in the last `limit` bytes of a file; one cut in two is not one of them."""
    try:
        with open(path, "rb") as handle:
            handle.seek(max(0, os.fstat(handle.fileno()).st_size - limit))
            lines = handle.read().splitlines()
    except OSError:
        return []
    return [row for row in map(as_object, lines) if row is not None]


def last_rows(tail: FileTail) -> Iterator[dict[str, Any]]:
    """The rows in the last `HISTORY_BYTES` of a file, leaving `tail` at the end of the last one."""
    tail.offset = max(0, tail.size() - HISTORY_BYTES)
    before = -1
    while tail.offset != before:
        before = tail.offset
        yield from tail.read_new()
