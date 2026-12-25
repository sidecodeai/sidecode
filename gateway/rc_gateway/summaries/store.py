"""The summaries, one row per open session, in ``DATA_DIR`` (A74).

The file follows the other stores: opened at 0600, WAL, and additive migrations for anything a
later change adds. A row holds a summary and its cursors, never what it was made from: the history
read from the computer and the text the model received live in memory for one refresh and are gone
after it. Overviews of projects are never written at all.

Writes and deletions go through one thread, in the order they were asked for. That is what lets the
hub's hooks delete a summary without waiting: a row being written as its session closes is gone a
moment later, whichever of the two was asked for first.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
from collections.abc import Callable, Collection
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..logging import logger
from ..migrations import Migration, apply_migrations
from .summary import Summary, summary_from

log = logger("rc_gateway.summaries.store")

#: The store's file under ``DATA_DIR``.
STORE_FILE = "summaries.sqlite3"
#: What a stored summary holds and means. A row of another format is made anew.
FORMAT = 1

#: Columns added since these tables' first release; see rc_gateway/migrations.py.
MIGRATIONS: tuple[Migration, ...] = ()

_COLUMNS = (
    "session_id, username, device_id, through_seq, checked_seq, summary, format, updated_at,"
    " failures, retry_at"
)


@dataclass(frozen=True)
class SummaryRow:
    session_id: str
    username: str
    device_id: str
    #: The highest `seq` whose event the summary holds, or that says nothing.
    through_seq: int = 0
    #: The session's indexed `last_seq` when its history was last read to the end; 0 before that.
    checked_seq: int = 0
    summary: Summary | None = None
    #: When the summary was last made, ms; 0 before the first.
    updated_at: int = 0
    #: Failures in a row, and when the back-off they earned ends (ms).
    failures: int = 0
    retry_at: int | None = None

    @property
    def reached(self) -> int:
        """How far the session's numbers had gone where this summary ends."""
        return max(self.through_seq, self.checked_seq)

    def is_due(self, last_seq: int) -> bool:
        """Whether the session, now at ``last_seq``, went on since."""
        return last_seq > self.reached


class SummaryStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()
        # A summary says what a person and their agents worked on: no more readable than the rest.
        os.chmod(self.path, 0o600)
        self._thread: ThreadPoolExecutor | None = None

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS session_summaries (
                    session_id    TEXT PRIMARY KEY,
                    username      TEXT NOT NULL,
                    device_id     TEXT NOT NULL,
                    through_seq   INTEGER NOT NULL,
                    checked_seq   INTEGER NOT NULL,
                    summary       TEXT,
                    format        INTEGER NOT NULL,
                    updated_at    INTEGER NOT NULL,
                    failures      INTEGER NOT NULL,
                    retry_at      INTEGER
                );
                CREATE INDEX IF NOT EXISTS session_summaries_user_idx
                    ON session_summaries(username);
                CREATE INDEX IF NOT EXISTS session_summaries_device_idx
                    ON session_summaries(device_id);
                """
            )
            apply_migrations(connection, MIGRATIONS)

    # ---- one thread, in order ----

    def _submit(self, work: Callable[..., Any], *args: Any) -> Future[Any]:
        if self._thread is None:
            self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="summaries")
        return self._thread.submit(work, *args)

    async def _run(self, work: Callable[..., Any], *args: Any) -> Any:
        """Do ``work`` in its turn. A caller that is cancelled leaves it to finish, so a deletion
        that was asked for happens."""
        return await asyncio.shield(asyncio.wrap_future(self._submit(work, *args)))

    async def close(self) -> None:
        """Let what was asked for reach the disk. Called once, when the gateway shuts down."""
        thread, self._thread = self._thread, None
        if thread is not None:
            await asyncio.to_thread(thread.shutdown)

    # ---- reads, at the start ----

    async def load(self) -> tuple[SummaryRow, ...]:
        """Everything kept, but the rows of another format, which are deleted."""
        rows: tuple[SummaryRow, ...] = await self._run(self._load)
        return rows

    def _load(self) -> tuple[SummaryRow, ...]:
        with self._connect() as connection:
            connection.execute("DELETE FROM session_summaries WHERE format<>?", (FORMAT,))
            rows = connection.execute(f"SELECT {_COLUMNS} FROM session_summaries").fetchall()
        return tuple(_from_row(row) for row in rows)

    # ---- writes ----

    async def write(self, row: SummaryRow) -> None:
        await self._run(self._write, row)

    def _write(self, row: SummaryRow) -> None:
        with self._connect() as connection:
            connection.execute(
                f"INSERT OR REPLACE INTO session_summaries({_COLUMNS})"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row.session_id,
                    row.username,
                    row.device_id,
                    row.through_seq,
                    row.checked_seq,
                    None if row.summary is None else _dumps(row.summary),
                    FORMAT,
                    row.updated_at,
                    row.failures,
                    row.retry_at,
                ),
            )

    # ---- deletions ----

    def discard(self, session_id: str) -> None:
        """Delete one session's summary without waiting for the disk: the hub's hooks ask for it."""
        self._submit(self._discard, (session_id,)).add_done_callback(_report)

    async def discard_all(self, session_ids: Collection[str]) -> None:
        await self._run(self._discard, tuple(session_ids))

    def _discard(self, session_ids: tuple[str, ...]) -> None:
        with self._connect() as connection:
            connection.executemany(
                "DELETE FROM session_summaries WHERE session_id=?",
                [(session_id,) for session_id in session_ids],
            )

    async def forget_device(self, device_id: str) -> None:
        await self._run(self._forget_device, device_id)

    def _forget_device(self, device_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM session_summaries WHERE device_id=?", (device_id,))

    async def forget_account(self, username: str) -> None:
        await self._run(self._forget_account, username)

    def _forget_account(self, username: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM session_summaries WHERE username=?", (username,))

    async def clear(self) -> int:
        """Delete every summary, and say how many there were."""
        return int(await self._run(self._clear))

    def _clear(self) -> int:
        with self._connect() as connection:
            return int(connection.execute("DELETE FROM session_summaries").rowcount)


def _report(done: Future[None]) -> None:
    """Runs on the store's thread: a deletion nobody waits for says so when it failed."""
    error = done.exception()
    if error is not None:
        log.error("deleting a session summary failed", error=type(error).__name__)


def _from_row(row: sqlite3.Row) -> SummaryRow:
    return SummaryRow(
        session_id=str(row["session_id"]),
        username=str(row["username"]),
        device_id=str(row["device_id"]),
        through_seq=int(row["through_seq"]),
        checked_seq=int(row["checked_seq"]),
        summary=_summary(row["summary"]),
        updated_at=int(row["updated_at"]),
        failures=int(row["failures"]),
        retry_at=None if row["retry_at"] is None else int(row["retry_at"]),
    )


def _dumps(summary: Summary) -> str:
    return json.dumps(summary.view(), ensure_ascii=False, separators=(",", ":"))


def _summary(raw: Any) -> Summary | None:
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return summary_from(data) if isinstance(data, dict) else None
