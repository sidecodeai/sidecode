"""Mirror Grok sessions a person started in a terminal.

Grok keeps one directory per session under `~/.grok/sessions/<encoded cwd>/<id>/`
and appends every ACP update to `updates.jsonl`, whether the session is driven
over ACP or by a person at the TUI. That log is the mirror: no attachment, no
configuration change, and `_meta.eventId` is a monotonic `<sessionId>-<n>`
counter, so a reader that remembers the last `n` it applied can resume exactly.
"""

from __future__ import annotations

import os
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...jsontext import as_object, loads
from ...tailing import FileTail
from ..base import Emit
from ..past import moment
from . import cursor, runtime
from .translate import GrokTranslator, session_update

MAX_SESSIONS = 50
MAX_AGE_DAYS = 14
UPDATES = "updates.jsonl"
# The programs whose processes write a session's update log: `grok`, and the
# launcher Grok ships as `agent`.
WRITERS = frozenset({"grok", "agent"})
SUMMARY = "summary.json"


@dataclass(slots=True, frozen=True)
class Title:
    """A session's title as Grok holds it, and whether a person chose it (A55).

    `manual` is Grok's `title_is_manual`: the title was set by `/rename`, so its
    own titling never replaces it.
    """

    text: str = ""
    manual: bool = False


@dataclass(slots=True)
class GrokSessionInfo:
    session_id: str
    path: str
    cwd: str
    title: str = ""
    # `title` was set by a manual `/rename`, which Grok never regenerates (A55).
    title_is_manual: bool = False
    model: str | None = None
    effort: str | None = None
    # In milliseconds, where the summary says.
    created_at: int | None = None
    size: int = 0
    mtime: float = 0.0

    @property
    def settings(self) -> dict[str, str]:
        """What the terminal chose, for the `meta` amendment A17 asks for."""
        fields: dict[str, str] = {}
        if self.model:
            fields["model"] = self.model
        if self.effort:
            fields["effort"] = self.effort
        return fields


def event_index(row: dict[str, Any]) -> int:
    """The `n` of an `<sessionId>-<n>` event id, or 0 when there is none."""
    params = row.get("params")
    return cursor.index_of(params) if isinstance(params, dict) else 0


def _summary(directory: Path) -> dict[str, Any]:
    try:
        return as_object((directory / SUMMARY).read_bytes()) or {}
    except OSError:
        return {}


def _cwd_of(directory: Path, summary: dict[str, Any]) -> str:
    info = summary.get("info")
    if isinstance(info, dict):
        cwd = info.get("cwd")
        if isinstance(cwd, str) and cwd:
            return cwd
    # The parent directory is the percent-encoded working directory.
    return urllib.parse.unquote(directory.parent.name)


def title_of(summary: dict[str, Any]) -> str:
    """The name Grok gave the conversation, in the order it prefers them."""
    for key in ("generated_title", "session_summary", "last_turn_summary"):
        value = summary.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def title_in(summary: dict[str, Any]) -> Title:
    """The title in one `summary.json`, and whether a person chose it."""
    text = title_of(summary)
    return Title(text, bool(text) and summary.get("title_is_manual") is True)


def session_dir(session_id: str, cwd: str) -> Path:
    """Where Grok keeps one session: the working directory, percent-encoded."""
    return runtime.sessions_dir() / urllib.parse.quote(cwd, safe="") / session_id


def title_for(session_id: str, cwd: str) -> Title:
    """The title Grok holds for one session, without walking the whole tree."""
    return title_in(_summary(session_dir(session_id, cwd)))


def read_info(path: Path, size: int, mtime: float) -> GrokSessionInfo:
    """What the summary beside an update log says of its session."""
    directory = path.parent
    summary = _summary(directory)
    effort = summary.get("reasoning_effort")
    model = summary.get("current_model_id")
    title = title_in(summary)
    return GrokSessionInfo(
        session_id=directory.name,
        path=str(path),
        cwd=_cwd_of(directory, summary),
        title=title.text,
        title_is_manual=title.manual,
        model=model if isinstance(model, str) and model else None,
        effort=effort if isinstance(effort, str) and effort else None,
        created_at=moment(summary.get("created_at")),
        size=size,
        mtime=mtime,
    )


def discover(limit: int = MAX_SESSIONS, max_age_days: int = MAX_AGE_DAYS) -> list[GrokSessionInfo]:
    """The most recent terminal sessions this device may mirror."""
    root = runtime.sessions_dir()
    if not root.is_dir():
        return []
    cutoff = time.time() - max_age_days * 86400
    candidates: list[tuple[float, Path]] = []
    for entry in root.glob(f"*/*/{UPDATES}"):
        try:
            stat = entry.stat()
        except OSError:
            continue
        if stat.st_mtime < cutoff or stat.st_size == 0:
            continue
        candidates.append((stat.st_mtime, entry))
    candidates.sort(key=lambda item: item[0], reverse=True)
    found: list[GrokSessionInfo] = []
    for mtime, path in candidates[:limit]:
        found.append(read_info(path, os.path.getsize(path), mtime))
    return found


@dataclass(slots=True)
class RegisteredSession:
    """One entry of Grok's cross-process registry: a TUI and the session it is in."""

    session_id: str
    pid: int
    cwd: str

    @property
    def live(self) -> bool:
        """Whether the process that registered the session is still running."""
        if self.pid <= 0:
            return False
        try:
            os.kill(self.pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            # Somebody else's process still exists; it is simply not ours to signal.
            return True
        except OSError:
            return False
        return True

    @property
    def gone(self) -> bool:
        """Whether the process that registered the session has ended and left its row behind.

        A row can name no process, and then says only that there is one.
        """
        return self.pid > 0 and not self.live


def _registry_rows() -> tuple[list[Any], bool]:
    """The registry as a list of entries, whichever shape Grok wrote it in.

    It is a list of objects today; a mapping keyed by session id is read as the
    same entries, so one reader serves both.
    """
    try:
        data = loads(runtime.active_sessions_file().read_bytes())
    except (OSError, ValueError):
        return [], False
    if isinstance(data, list):
        return data, True
    if not isinstance(data, dict):
        return [], False
    rows: list[Any] = []
    for session_id, value in data.items():
        if isinstance(value, dict):
            rows.append({**value, "session_id": session_id})
        else:
            rows.append(session_id)
    return rows, True


def active_entries() -> tuple[list[RegisteredSession], bool]:
    """The TUIs Grok's registry lists, and whether the registry answered at all.

    `~/.grok/active_sessions.json` is written only by TUIs, so an ACP-created
    session never appears in it; it is the one signal there is that a person is
    sitting in a session (A28).
    """
    rows, known = _registry_rows()
    return _entries(rows), known


def _entries(rows: list[Any]) -> list[RegisteredSession]:
    found: list[RegisteredSession] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        session_id = ""
        for key in ("session_id", "sessionId", "id"):
            value = row.get(key)
            if isinstance(value, str) and value:
                session_id = value
                break
        if not session_id:
            continue
        pid = row.get("pid")
        cwd = row.get("cwd")
        found.append(
            RegisteredSession(
                session_id=session_id,
                pid=int(pid) if isinstance(pid, int) else 0,
                cwd=cwd if isinstance(cwd, str) else "",
            )
        )
    return found


def active_ids() -> tuple[set[str], bool]:
    """The sessions Grok's cross-process registry has a TUI in, and whether it answered.

    `~/.grok/active_sessions.json` is written only when `[cli] session_registry`
    is on, and a TUI that crashed leaves its row in it. So the registry only ever
    says that somebody is in a session: whoever does not find one here asks the
    operating system who holds the log open.
    """
    rows, known = _registry_rows()
    if not known:
        return set(), False
    ids = {row for row in rows if isinstance(row, str) and row}
    ids.update(entry.session_id for entry in _entries(rows) if not entry.gone)
    return ids, True


@dataclass(slots=True)
class GrokTailer:
    """Reads new updates for one session and turns them into events."""

    path: str
    cwd: str
    # The last `eventId` index a previous run applied: rows at or below it are
    # skipped, which is what lets a tail resume without re-reading the file.
    resume_from: int = 0
    # The highest index seen so far, remembered for the next start. It is not
    # used to filter, because Grok writes an event id slightly out of order: an
    # `agent_message_chunk` lands after the hook rows that follow it.
    cursor: int = 0
    running: bool = False
    translator: GrokTranslator = field(default_factory=GrokTranslator)
    tail: FileTail = field(init=False)

    def __post_init__(self) -> None:
        self.tail = FileTail(path=self.path)

    @property
    def offset(self) -> int:
        return self.tail.offset

    @offset.setter
    def offset(self, value: int) -> None:
        self.tail.offset = value

    @property
    def busy(self) -> bool:
        """Whether a turn is in progress, as the rows read so far leave it."""
        return self.running

    def read_new(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for row in self.tail.read_new():
            index = event_index(row)
            if index and index <= self.resume_from:
                continue
            self.cursor = max(self.cursor, index)
            rows.append(row)
        return rows

    def translate(self, row: dict[str, Any]) -> list[Emit]:
        method = str(row.get("method") or "")
        params = row.get("params")
        if not isinstance(params, dict):
            return []
        found = session_update(method, params)
        if found is None:
            return []
        kind, _ = found
        if kind == "turn_completed":
            self.running = False
        elif kind == "user_message_chunk" or self._of_a_prompt(params):
            # Every row a turn produces names the prompt it belongs to, so a
            # mirror that attaches mid-turn still reports the session as running.
            self.running = True
        return self.translator.notification(method, params)

    @staticmethod
    def _of_a_prompt(params: dict[str, Any]) -> bool:
        meta = params.get("_meta")
        return isinstance(meta, dict) and bool(meta.get("promptId"))
