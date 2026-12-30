"""Incremental JSONL tailing shared by both mirroring backends.

Growth is measured with `st_size`, never `st_mtime`: resuming an agent session
touches mtime without appending a byte. The file's `(device, inode)` pair is
tracked as well so a rotated or replaced file restarts from the beginning
instead of silently skipping its content.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, BinaryIO

from .jsontext import as_object

READ_CHUNK = 4 * 1024 * 1024
# The longest row that is read whole: one with pictures in it is some megabytes long.
LONGEST_ROW = 16 * 1024 * 1024


def lines(handle: BinaryIO) -> Iterator[tuple[int, bytes]]:
    """The lines of a file and where each begins, none further than `LONGEST_ROW`.

    The rest of a longer one is passed over, so it costs itself and not the memory.
    """
    at = 0
    while line := handle.readline(LONGEST_ROW):
        yield at, line
        at += len(line)
        while len(line) == LONGEST_ROW and not line.endswith(b"\n"):
            line = handle.readline(LONGEST_ROW)
            at += len(line)


@dataclass(slots=True)
class FileTail:
    path: str
    offset: int = 0
    identity: tuple[int, int] | None = field(default=None)
    skipped_records: int = 0

    def stat(self) -> os.stat_result | None:
        try:
            return os.stat(self.path)
        except OSError:
            return None

    def size(self) -> int:
        stat = self.stat()
        return stat.st_size if stat else 0

    def seek_to_end(self) -> None:
        stat = self.stat()
        if stat is None:
            return
        self.offset = stat.st_size
        self.identity = (stat.st_dev, st_ino(stat))

    def read_new(self) -> list[dict[str, Any]]:
        """Return the JSON rows appended since the previous read."""
        stat = self.stat()
        if stat is None:
            return []
        identity = (stat.st_dev, st_ino(stat))
        if self.identity is not None and identity != self.identity:
            self.offset = 0
        self.identity = identity
        if stat.st_size < self.offset:
            self.offset = 0
        if stat.st_size == self.offset:
            return []
        try:
            with open(self.path, "rb") as handle:
                handle.seek(self.offset)
                data = handle.read(min(READ_CHUNK, stat.st_size - self.offset))
        except OSError:
            return []
        consumed = data.rfind(b"\n")
        if consumed == -1:
            # One record longer than a chunk would otherwise be re-read forever.
            # Skip past it: a single lost row beats a permanently stuck mirror.
            if stat.st_size - self.offset > READ_CHUNK:
                self.offset += len(data)
                self.skipped_records += 1
            return []
        self.offset += consumed + 1
        rows: list[dict[str, Any]] = []
        for line in data[: consumed + 1].splitlines():
            # None for what is not JSON, or not even UTF-8: the rest of a row that a mark put
            # at a file's end landed inside, a character's bytes and all.
            row = as_object(line)
            if row is not None:
                rows.append(row)
        return rows


def st_ino(stat: os.stat_result) -> int:
    return int(stat.st_ino)
