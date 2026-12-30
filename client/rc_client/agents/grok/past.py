"""Grok's sessions, read from the folder it keeps for each without starting it (A81).

`~/.grok/sessions/<folder>/<id>/` has a `summary.json` with the title and the directory, and an
`updates.jsonl` with everything that was said. A subagent's session lies among the others, and only
the session that started it knows: it keeps a `subagents/<id>/meta.json` for each.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ...jsontext import as_object
from ..odd_rows import spared
from ..past import OpenedSession, PastPage, PastQuery, PastSession, first_words, moment, title_line
from ..past_files import SessionFile, SessionFiles, head_rows, last_rows, session_file
from ..past_rows import HistoryRows
from . import runtime, sessions
from .sessions import UPDATES, GrokSessionInfo, GrokTailer

# How far into the log the first message is looked for when Grok gave the session no title.
HEAD_BYTES = 1024 * 1024
# What a `meta.json` may name its subagent's session by.
_CHILD_KEYS = ("subagent_id", "session_id", "child_session_id")


def page(query: PastQuery) -> PastPage:
    children = _children()
    return FILES.page((file for file in _files() if file and file.name not in children), query)


def open_session(session_id: str) -> OpenedSession | None:
    file = max((each for each in _files() if each and each.name == session_id), default=None)
    past = FILES.read(file) if file is not None else None
    if file is None or past is None or session_id in _children():
        return None
    tailer = GrokTailer(path=file.path, cwd=past.cwd)
    rows = HistoryRows(past.created_at or past.updated_at)
    for row in last_rows(tailer.tail):
        tailer.cursor = max(tailer.cursor, sessions.event_index(row))
        rows.add(spared(tailer.translate, row), _written_at(row))
    rows.add(tailer.translator.close_streams(), None)
    info = _info(file)
    return OpenedSession(
        past,
        events=rows.events(),
        settings=info.settings,
        path=file.path,
        offset=tailer.offset,
        cursor=tailer.cursor,
    )


def _files() -> Iterator[SessionFile | None]:
    for path in runtime.sessions_dir().glob(f"*/*/{UPDATES}"):
        yield session_file(path, path.parent.name)


def _children() -> set[str]:
    """The sessions that a subagent ran in, as the sessions that started them have noted."""
    found: set[str] = set()
    for path in runtime.sessions_dir().glob("*/*/subagents/*/meta.json"):
        found.add(path.parent.name)
        try:
            meta = as_object(path.read_bytes())
        except OSError:
            continue
        if meta is not None:
            found.update(str(meta[key]) for key in _CHILD_KEYS if meta.get(key))
    return found


def _written_at(row: dict[str, Any]) -> int | None:
    params = row.get("params")
    meta = params.get("_meta") if isinstance(params, dict) else None
    stamp = moment(meta.get("agentTimestampMs")) if isinstance(meta, dict) else None
    return stamp or moment(row.get("timestamp"))


def _info(file: SessionFile) -> GrokSessionInfo:
    return sessions.read_info(Path(file.path), file.size, file.written_ns / 1e9)


def _describe(file: SessionFile) -> PastSession | None:
    info = _info(file)
    title = title_line(info.title) or _first_message(file, info.cwd)
    if not title or not info.cwd:
        # The TUI makes a session as it starts, and names it when something is said.
        return None
    return PastSession(
        session_id=file.name,
        cwd=info.cwd,
        title=title,
        updated_at=file.updated_at,
        created_at=info.created_at,
        named=info.title_is_manual,
    )


def _first_message(file: SessionFile, cwd: str) -> str:
    tailer = GrokTailer(path=file.path, cwd=cwd)
    for row in head_rows(file.path, HEAD_BYTES):
        for emit in spared(tailer.translate, row):
            words = first_words(str(emit.fields.get("text") or ""))
            if emit.kind == "user_message" and words:
                return words
    return ""


FILES = SessionFiles(_describe)
