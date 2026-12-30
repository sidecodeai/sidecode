"""Claude Code's sessions, read from its transcripts without starting it (A81).

There is one file per session, `~/.claude/projects/<folder>/<id>.jsonl`, and its name is what
`claude --resume` takes. Files of hundreds of megabytes are usual, so a page reads only a file's
two ends: the beginning has the folder and the first message, and Claude Code writes a session's
title again near the end, where its own picker looks for it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from ...attachments import split_prompt
from ..base import Emit
from ..odd_rows import spared
from ..past import OpenedSession, PastPage, PastQuery, PastSession, first_words, moment, title_line
from ..past_files import SessionFile, SessionFiles, head_rows, last_rows, session_file, tail_rows
from ..past_rows import HistoryRows
from . import transcripts
from .transcripts import Title, TranscriptTailer, _text_of

# How far into a file its first message is looked for: a row can hold a picture.
HEAD_BYTES = 2 * 1024 * 1024
TAIL_BYTES = 64 * 1024
# An older Claude Code kept its subagents' transcripts beside the sessions, under this name.
SUBAGENT_FILES = "agent-"
_APP_MESSAGE = re.compile(
    r'<channel source="rc"[^>]{0,200}?message_id="([^"]{1,64})"[^>]{0,200}>\n?(.*?)\n?</channel>',
    re.DOTALL,
)
_TOLD = frozenset(
    {transcripts.CHANNEL_DELIVERED, transcripts.CHANNEL_ABSORBED, transcripts.STEER_DELIVERED}
)


def page(query: PastQuery) -> PastPage:
    return FILES.page(_files(), query)


def open_session(session_id: str) -> OpenedSession | None:
    path = transcripts.find_transcript(session_id)
    file = session_file(path, session_id) if path is not None else None
    past = FILES.read(file) if file is not None else None
    if file is None or past is None:
        return None
    conversation = Conversation(TranscriptTailer(path=file.path, cwd=past.cwd))
    rows = HistoryRows(past.created_at or past.updated_at)
    for row in last_rows(conversation.tailer.tail):
        rows.add(spared(conversation.read, row), moment(row.get("timestamp")))
    return OpenedSession(
        past,
        events=rows.events(),
        settings=transcripts.latest_settings(file.path),
        path=file.path,
        offset=conversation.tailer.offset,
    )


def _files() -> Iterator[SessionFile | None]:
    for path in transcripts.session_paths():
        if not path.name.startswith(SUBAGENT_FILES):
            yield session_file(path, path.stem)


@dataclass(slots=True)
class Conversation:
    """A transcript's rows as the conversation they hold.

    What was sent to a terminal's session from an app is only announced by the translator, because
    the app that sent it has the message already. Here nobody has it, so it is read out of the tag
    it was injected in, under the id the app gave it.
    """

    tailer: TranscriptTailer
    _sent: dict[str, str] = field(default_factory=dict)

    def read(self, row: dict[str, Any]) -> list[Emit]:
        for text in _texts(row):
            self._sent.update(_APP_MESSAGE.findall(text))
        emits: list[Emit] = []
        for emit in self.tailer.translate(row):
            if emit.kind not in _TOLD:
                emits.append(emit)
                continue
            ids = emit.fields.get("message_ids") or [emit.fields.get("message_id")]
            emits.extend(self._message(str(each)) for each in ids if each in self._sent)
        return emits

    def _message(self, message_id: str) -> Emit:
        said, files = split_prompt(self._sent[message_id])
        fields: dict[str, Any] = {"block_id": message_id, "text": said, "source": "remote"}
        if files:
            fields["attachments"] = files
        return Emit("user_message", fields)


def _texts(row: dict[str, Any]) -> Iterator[str]:
    message, attachment = row.get("message"), row.get("attachment")
    if row.get("type") == "user" and isinstance(message, dict):
        yield _text_of(message.get("content"))
    if isinstance(attachment, dict):
        for value in (attachment.get("prompt"), attachment.get("content")):
            for item in value if isinstance(value, list) else [value]:
                yield item if isinstance(item, str) else _text_of([item])


@dataclass(slots=True)
class _Opening:
    """What the beginning of a transcript says."""

    cwd: str = ""
    created_at: int | None = None
    words: str = ""
    # Whether anything was said to Claude at all: a file can hold only a `/clear` or a hook's row.
    spoken: bool = False
    title: Title | None = None


def _describe(file: SessionFile) -> PastSession | None:
    opening = _opening(file)
    if opening is None or not opening.cwd:
        return None
    if not opening.spoken and file.size <= HEAD_BYTES:
        return None
    end = tail_rows(file.path, TAIL_BYTES)
    title = _current(map(transcripts.read_title, end)) or opening.title
    branches = [row["gitBranch"] for row in end if isinstance(row.get("gitBranch"), str)]
    return PastSession(
        session_id=file.name,
        cwd=opening.cwd,
        title=title_line(title.text) if title is not None else opening.words,
        updated_at=file.updated_at,
        created_at=opening.created_at,
        branch=(branches[-1] if branches else "") or None,
        named=title is not None and title.by_user,
    )


def _opening(file: SessionFile) -> _Opening | None:
    """The beginning, as far as the first words anybody said; None for a subagent's file."""
    found = _Opening()
    conversation = Conversation(TranscriptTailer(path=file.path, cwd=""))
    titles: list[Title | None] = []
    for row in head_rows(file.path, HEAD_BYTES):
        if row.get("isSidechain"):
            return None
        found.cwd = found.cwd or str(row.get("cwd") or "")
        found.created_at = found.created_at or moment(row.get("timestamp"))
        titles.append(transcripts.read_title(row))
        for emit in spared(conversation.read, row):
            _hear(found, emit)
        if found.words and found.cwd:
            break
    found.title = _current(titles)
    return found


def _hear(found: _Opening, emit: Emit) -> None:
    if emit.kind == "user_message" and emit.fields.get("source") != "agent":
        text = str(emit.fields.get("text") or "")
        found.words = found.words or first_words(text) or _file_names(emit)
        found.spoken = found.spoken or bool(found.words)
    elif emit.kind in ("assistant_text", "tool_call"):
        found.spoken = True


def _file_names(emit: Emit) -> str:
    """The files of a message that has no words, which name it as they name one in the list."""
    if emit.fields.get("text"):
        return ""
    files = emit.fields.get("attachments") or []
    return title_line(", ".join(str(file.get("name") or "") for file in files))


def _current(titles: Iterable[Title | None]) -> Title | None:
    """The title in force after these rows: the last a person gave, else the last of Claude's."""
    known = [title for title in titles if title is not None]
    chosen = [title for title in known if title.by_user] or known
    return chosen[-1] if chosen else None


FILES = SessionFiles(_describe)
