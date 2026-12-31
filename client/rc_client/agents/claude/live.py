"""Claude Code's own record of a running CLI: `<claude home>/sessions/<pid>.json`.

Claude Code writes one small file per interactive process, one it keeps in the background included,
and keeps its `sessionId` current across `/resume`, `/clear` and compaction. That is the account of
which session a terminal is in that the channel bridge cannot give, because its environment is fixed
when the CLI starts, and that a `SessionStart` hook cannot give when it fired while the daemon was
down. The device sets it against what the hook said, by when each was said: the later word names the
session.

The format is Claude Code's and is not documented, so a file that does not look as expected says
nothing, and fields this module does not read are ignored.

The record also says what the CLI is doing: `status` is `busy`, `idle` or `waiting`, and
`waitingFor` says on what. While any dialog of its own is open, its usage-limit menu among them, it
is `waiting` for `dialog open` (A63). Idle with a shell command of its own still at work in the
background is `shell` (read in 2.1.291). `statusUpdatedAt` is when that last changed.

The record of a session Claude Code goes on running in the background says so in `kind`, and names
in `jobId` the job `claude stop` takes (A72). One that lacks either is an ordinary session's.

A record belongs to the process it was written for, and its pid may be somebody else's by now.
`procStart` is that process's start time as `ps -o lstart=` prints it in UTC and the C locale,
which is how `procscan` reports every start time on macOS. On Linux the two are written
differently and cannot be set against each other. One kind of record can be told there all the
same, a background session's: the device's bridge, a child of that very process, has the name of
the job in its environment, and no other process's record gives it. The environment alone says
nothing, since everything started from a background session inherits it (A72).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ...channel import wire
from . import runtime

MAX_RECORD_BYTES = 64 * 1024
_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
BACKGROUND = "bg"
WAITING = "waiting"
DIALOG_OPEN = "dialog open"
IDLE = ("idle", "shell")


@dataclass(frozen=True, slots=True)
class LiveRecord:
    """What a record says: the process, the session it is in, and when the process started.

    `updated_at` is when Claude Code last wrote the record, in milliseconds since the epoch, or
    0 when the record does not say. What the record names is the session the process was in then.
    """

    pid: int
    session_id: str
    started: str
    updated_at: int = 0
    # How the process was started: `cli` for a terminal, something else for an IDE's panel
    # or an SDK; empty when the record does not say.
    entrypoint: str = ""
    # What runs the process: `interactive` for one somebody started, `bg` for one Claude Code
    # keeps in the background; empty when the record does not say.
    kind: str = ""
    # The name `claude stop` knows a background session by; empty for any other.
    job_id: str = ""

    @property
    def background(self) -> bool:
        """Whether Claude Code runs this session in the background and says how to stop it."""
        return self.kind == BACKGROUND and bool(self.job_id)


def sessions_dir() -> Path:
    return runtime.CLAUDE_HOME / "sessions"


def read_records() -> dict[int, LiveRecord]:
    """Every record in Claude Code's sessions folder that names a session, by pid."""
    try:
        paths = sorted(sessions_dir().glob("*.json"))
    except OSError:
        return {}
    records: dict[int, LiveRecord] = {}
    for path in paths:
        record = _parse(path)
        if record is not None:
            records[record.pid] = record
    return records


def verified(
    records: Mapping[int, LiveRecord], pid: int, started: str | None, job_id: str = ""
) -> LiveRecord | None:
    """The record of this process, when it is the process's own.

    `started` is the process's start time as `procscan` reports it, and decides wherever it can be
    set against the record's. Where it cannot, or could not be read, `job_id` does, the background
    job that the environment of the process's bridge names: the record has to name the same one.
    """
    record = records.get(pid)
    if record is None:
        return None
    if started is not None and record.started == _plain(started):
        return record
    if started is not None and not started.isdigit():
        # Two dates that differ are two processes, and the record is of the one that had this pid
        # before. On Linux `started` counts clock ticks, which say nothing against a date.
        return None
    return record if job_id and record.job_id == job_id else None


def dialog_open(pid: int, session_id: str) -> bool | None:
    """Whether this CLI's record says a dialog of its own is open, or None when it says nothing.

    Only the record of this pid that names this session counts, and only one that says what the
    CLI is doing: a Claude Code that writes no `status` has nothing to say here.
    """
    payload = _own(pid, session_id)
    status = payload.get("status")
    if not isinstance(status, str) or not status:
        return None
    return status == WAITING and payload.get("waitingFor") == DIALOG_OPEN


def idle_since(pid: int, session_id: str) -> int | None:
    """Since when this CLI's record says that it is idle, in milliseconds since the epoch.

    None where it says anything else, or nothing, by the same measure as `dialog_open`.
    """
    payload = _own(pid, session_id)
    if payload.get("status") not in IDLE:
        return None
    return _whole(payload.get("statusUpdatedAt")) or None


def _own(pid: int, session_id: str) -> dict[str, object]:
    """The record of this pid where it names this session, and an empty one otherwise."""
    payload = _load(sessions_dir() / f"{pid}.json") or {}
    named = payload.get("pid", pid) == pid and payload.get("sessionId") == session_id
    return payload if named else {}


def _load(path: Path) -> dict[str, object] | None:
    """A record's JSON, or None for anything that is not one."""
    # A regular file only: opening a pipe left under a record's name would wait for a writer.
    if not path.stem.isdigit() or not path.is_file():
        return None
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_RECORD_BYTES + 1)
        payload = json.loads(raw) if len(raw) <= MAX_RECORD_BYTES else None
    except (OSError, ValueError, RecursionError):
        return None
    return payload if isinstance(payload, dict) else None


def _parse(path: Path) -> LiveRecord | None:
    payload = _load(path)
    pid = int(path.stem) if path.stem.isdigit() else 0
    if payload is None or payload.get("pid", pid) != pid:
        return None
    session_id, started = payload.get("sessionId"), payload.get("procStart")
    if not isinstance(session_id, str) or not _SESSION_ID.fullmatch(session_id):
        return None
    if not isinstance(started, str) or not started.strip():
        return None
    job_id = _word(payload.get("jobId"))
    return LiveRecord(
        pid=pid,
        session_id=session_id,
        started=_plain(started),
        updated_at=_whole(payload.get("updatedAt")),
        entrypoint=_word(payload.get("entrypoint")),
        kind=_word(payload.get("kind")),
        job_id=job_id if wire.JOB_ID.fullmatch(job_id) else "",
    )


def _word(value: object) -> str:
    return value if isinstance(value, str) else ""


def _whole(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _plain(started: str) -> str:
    """The start time with its spacing made one: `ps` pads a single-digit day with a space."""
    return " ".join(started.split())
