"""Codex's sessions, from the shared daemon or, without one, from the rollouts on disk (A81).

The daemon has them all, whatever became of their files, so it is asked whenever it is there.
Codex packs a rollout away as `.jsonl.zst` when it is a week old and moves an archived one to
`archived_sessions/`, and neither can be read here: with no daemon a page has what is left, the
plain rollouts, and their titles are the first message, because a name is not in them.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

from ...errors import AgentStarting, RcError
from ...rounds import own_thread
from .. import budget
from ..odd_rows import spared
from ..past import OpenedSession, PastPage, PastQuery, PastSession, first_words, moment
from ..past_files import SessionFile, SessionFiles, head_rows, last_rows, session_file
from ..past_rows import HistoryRows
from . import rollouts
from .daemon import past as in_daemon
from .heads import read_head
from .messages import plain_message
from .rollouts import RolloutTailer

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .daemon.service import CodexDaemonService

HEAD_BYTES = 2 * 1024 * 1024
# How long a page waits for a daemon that is being reached when no request set an allowance.
ATTEMPT_WAIT = 10.0
THREAD = "past-codex"
CHANGED = "the Codex daemon has started or stopped on this device; look again from the start"


async def page(daemon: CodexDaemonService | None, query: PastQuery) -> PastPage:
    reached = daemon if daemon is not None and await _reached(daemon) else None
    if query.after is not None and in_daemon.is_position(query.after) != (reached is not None):
        # The daemon has come or gone since the page before, and the two do not go on from each
        # other: what the one lists the other may not have.
        raise RcError("agent_unavailable", CHANGED)
    if reached is not None:
        return await in_daemon.page(reached.client, query)
    return await own_thread(THREAD, FILES.page, _files(), query)


async def open_session(daemon: CodexDaemonService | None, session_id: str) -> OpenedSession | None:
    if daemon is not None and await _reached(daemon):
        return await in_daemon.open_session(daemon.client, session_id)
    return await own_thread(THREAD, _open_file, session_id)


async def _reached(daemon: CodexDaemonService) -> bool:
    """Whether the daemon answers; one that is being reached is waited for."""
    if not daemon.ready and not await daemon.settled(budget.left(ATTEMPT_WAIT)):
        raise AgentStarting("codex")
    return daemon.ready


def _files() -> Iterator[SessionFile | None]:
    for path in rollouts.session_paths():
        yield session_file(path, path.stem)


def _open_file(session_id: str) -> OpenedSession | None:
    paths = rollouts.rollout_paths({session_id}).get(session_id, [])
    found = [file for file in map(_as_file, paths) if file is not None]
    file = max(found, default=None)
    past = FILES.read(file) if file is not None else None
    if file is None or past is None or past.session_id != session_id:
        return None
    tailer = RolloutTailer(path=file.path, cwd=past.cwd)
    rows = HistoryRows(past.created_at or past.updated_at)
    for row in last_rows(tailer.tail):
        said = map(plain_message, spared(tailer.translate, row))
        rows.add(said, moment(row.get("timestamp")))
    return OpenedSession(past, events=rows.events(), path=file.path, offset=tailer.offset)


def _as_file(path: str) -> SessionFile | None:
    return session_file(Path(path), Path(path).stem)


def _describe(file: SessionFile) -> PastSession | None:
    head = read_head(file.path)
    if head is None or not head.owned or not head.thread_id:
        return None
    tailer = RolloutTailer(path=file.path, cwd=head.cwd)
    words, created_at, spoken = "", None, False
    for row in head_rows(file.path, HEAD_BYTES):
        created_at = created_at or moment(row.get("timestamp"))
        for emit in map(plain_message, spared(tailer.translate, row)):
            spoken = spoken or emit.kind in ("user_message", "assistant_text", "tool_call")
            if emit.kind == "user_message":
                words = words or first_words(str(emit.fields.get("text") or ""))
        if words:
            break
    if not spoken:
        return None
    return PastSession(head.thread_id, head.cwd, words, file.updated_at, created_at)


FILES = SessionFiles(_describe)
