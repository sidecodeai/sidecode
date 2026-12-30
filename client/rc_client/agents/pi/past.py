"""pi's sessions, read from their files without starting it (A81).

One file per session, `~/.pi/agent/sessions/--<folder>--/<timestamp>_<id>.jsonl`: a header with
the id and the directory, then an entry per line. A name can stand anywhere in it and the last one
counts, so a file is read to its end, though only the entries that can say something are parsed.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ...attachments import split_prompt
from ...tailing import lines
from ..past import OpenedSession, PastPage, PastQuery, PastSession, first_words, moment, title_line
from ..past_files import HISTORY_BYTES, SessionFile, SessionFiles, session_file
from ..past_rows import HistoryRows
from . import runtime
from .history import MESSAGE, replay
from .session_file import SESSION_ID, branch, find, parse_entry, read_header
from .translate import text_of

NAME = "session_info"


def page(query: PastQuery) -> PastPage:
    return FILES.page(_files(), query)


def open_session(session_id: str) -> OpenedSession | None:
    path = find(session_id)
    file = _as_file(path) if path is not None else None
    past = FILES.read(file) if file is not None else None
    if file is None or past is None:
        return None
    entries = branch(session_id, file.path, limit=HISTORY_BYTES)
    rows = HistoryRows(past.created_at or past.updated_at)
    rows.add(replay(entries), None)
    return OpenedSession(past, events=rows.events(), settings=_settings(entries), path=file.path)


def _files() -> Iterator[SessionFile | None]:
    return map(_as_file, runtime.sessions_dir().glob("*/*.jsonl"))


def _as_file(path: Path) -> SessionFile | None:
    session_id = path.stem.partition("_")[2]
    return session_file(path, session_id) if SESSION_ID.fullmatch(session_id) else None


def _describe(file: SessionFile) -> PastSession | None:
    header = read_header(Path(file.path))
    cwd = str(header.get("cwd") or "") if header is not None else ""
    if header is None or header.get("id") != file.name or not cwd:
        return None
    name, words, spoken = _said(file)
    if not spoken:
        return None
    return PastSession(
        session_id=file.name,
        cwd=cwd,
        title=name or words,
        updated_at=file.updated_at,
        created_at=moment(header.get("timestamp")),
        named=bool(name),
    )


def _said(file: SessionFile) -> tuple[str, str, bool]:
    """The session's name, its first words, and whether anybody said anything in it."""
    name, words, spoken = "", "", False
    try:
        with open(file.path, "rb") as handle:
            for _, raw in lines(handle):
                if words and NAME.encode() not in raw:
                    continue
                entry = parse_entry(raw) or {}
                if entry.get("type") == NAME:
                    name = title_line(str(entry.get("name") or ""))
                elif entry.get("type") == MESSAGE and not words:
                    said = _message(entry.get("message"))
                    spoken = spoken or said is not None
                    words = said or ""
    except OSError:
        return "", "", False
    return name, words, spoken


def _message(message: Any) -> str | None:
    """The first words of a person's message; None when it is not a person's."""
    if not isinstance(message, dict) or message.get("role") != "user":
        return None
    said, files = split_prompt(text_of(message.get("content")))
    return first_words(said) or title_line(", ".join(str(file["name"]) for file in files))


def _settings(entries: list[dict[str, Any]]) -> dict[str, str]:
    """The model and the thinking level in force at the end of the session's branch."""
    found: dict[str, str] = {}
    for entry in entries:
        if entry.get("type") == "model_change" and entry.get("modelId"):
            found["model"] = f"{entry.get('provider')}/{entry['modelId']}"
        elif entry.get("type") == "thinking_level_change" and entry.get("thinkingLevel"):
            found["effort"] = str(entry["thinkingLevel"])
    return found


FILES = SessionFiles(_describe)
