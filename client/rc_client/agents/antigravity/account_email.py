"""The Antigravity account's email, from the lines `agy` writes about its sign-in in its logs (A68).

No interface of `agy`'s names the signed-in account, and the device reads none of its credentials.
`agy` writes the email in its own debug logs, under `~/.gemini/antigravity-cli/log`, as
`OAuth: authenticated successfully as <email>` and `applyAuthResult: email=<email>`. For a
`device.agents` reply the device looks at the newest few of those logs, at most the last two
megabytes of each, and takes the last such line of the newest log that has one; an email of
another shape is none. A log is read again only once it changed. This is best effort: logs that are
gone, or a format `agy` changes, leave the account without an email. Nothing else under `~/.gemini`
is opened, and the device's own log says whether an email was found, never which.
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from ...logging_setup import logger

log = logger("rc_client.antigravity.account_email")

NEWEST = 5
TAIL_BYTES = 2 * 1024 * 1024
_LINE = re.compile(
    r"(?:OAuth: authenticated successfully as |applyAuthResult: email=)([^\s\"'`,;<>()\[\]{}]*)"
)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")

# A log's modification time in nanoseconds and its size: what tells that it changed.
Stamp = tuple[int, int]


def log_dir() -> Path:
    """Where `agy` writes its logs, on every system."""
    return Path.home() / ".gemini" / "antigravity-cli" / "log"


@dataclass(frozen=True, slots=True)
class _Read:
    """What one log said when it was last read: whether it has a sign-in line, and the email."""

    stamp: Stamp
    named: bool
    email: str | None


class AccountEmail:
    """The email the newest of `agy`'s logs names, each log read again only once it changed."""

    def __init__(self) -> None:
        self._reads: dict[str, _Read] = {}
        self._found: bool | None = None
        self._lock = threading.Lock()

    def read(self) -> str | None:
        """The account's email, or None; blocking, so the caller runs it on a worker thread."""
        with self._lock:
            reads: dict[str, _Read] = {}
            email = None
            for path, stamp in _newest(log_dir()):
                read = reads[path] = self._read(path, stamp)
                if read.named:
                    email = read.email
                    break
            self._reads = reads
            self._say(email is not None)
            return email

    def _read(self, path: str, stamp: Stamp) -> _Read:
        kept = self._reads.get(path)
        if kept is not None and kept.stamp == stamp:
            return kept
        try:
            text = _tail(path, stamp[1])
        except OSError:
            return _Read(stamp, False, None)
        named = _LINE.findall(text)
        if not named:
            return _Read(stamp, False, None)
        email = named[-1]
        return _Read(stamp, True, email if _EMAIL.fullmatch(email) else None)

    def _say(self, found: bool) -> None:
        if found != self._found:
            self._found = found
            if found:
                log.info("agy's log names the Antigravity account's email")
            else:
                log.info("agy's logs name no Antigravity account email")


def _newest(folder: Path) -> list[tuple[str, Stamp]]:
    """The newest `.log` files in `folder`, newest first; none when it cannot be listed."""
    logs: list[tuple[str, Stamp]] = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if not entry.name.endswith(".log"):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                logs.append((entry.path, (info.st_mtime_ns, info.st_size)))
    except OSError:
        return []
    logs.sort(key=lambda item: item[1][0], reverse=True)
    return logs[:NEWEST]


def _tail(path: str, size: int) -> str:
    """The last `TAIL_BYTES` of a log, without the line the cut falls in."""
    start = max(0, size - TAIL_BYTES)
    with open(path, "rb") as handle:
        handle.seek(start)
        data = handle.read(TAIL_BYTES)
    text = data.decode("utf-8", "replace")
    return text.partition("\n")[2] if start else text
