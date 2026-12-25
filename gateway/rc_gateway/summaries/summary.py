"""What a session's summary and a project's overview hold, and how they are read from JSON (A74).

The JSON was written by a model that read untrusted text, so it is untrusted as well: every text
goes through the board's ``untrusted`` (one line, no angle brackets, cut to its limit), every entry
is checked on its own and a bad one is left out. What the store kept is read back the same way.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..board.window import untrusted
from .limits import (
    ENTRY_CHARS,
    OVERVIEW_ENTRIES,
    OVERVIEW_TEXT_CHARS,
    SUMMARY_ATTENTION,
    SUMMARY_CONCLUSIONS,
    SUMMARY_PROGRESS,
    SUMMARY_TEXT_CHARS,
)

#: What needs attention, by kind.
BLOCKED = "blocked"
WAITING = "waiting"
FAILING = "failing"
RISK = "risk"
KINDS = frozenset({BLOCKED, WAITING, FAILING, RISK})

Fields = Mapping[str, Any]


@dataclass(frozen=True)
class Attention:
    kind: str
    text: str


@dataclass(frozen=True)
class Summary:
    """Where one session stands, as the model put it."""

    text: str
    progress: tuple[str, ...] = ()
    conclusions: tuple[str, ...] = ()
    attention: tuple[Attention, ...] = ()

    def view(self) -> dict[str, Any]:
        """As the store keeps it, and as the model is given it back."""
        return {
            "text": self.text,
            "progress": list(self.progress),
            "conclusions": list(self.conclusions),
            "attention": [{"kind": item.kind, "text": item.text} for item in self.attention],
        }


@dataclass(frozen=True)
class Source:
    """One session as an overview is made of it."""

    session_id: str
    title: str
    #: The session's state in words the model is told.
    state: str
    summary: Summary
    #: Whether the summary holds the session's history to its end, and when it was made, ms.
    whole: bool
    made_at: int
    #: When the session last said something, ms.
    said_at: int


@dataclass(frozen=True)
class Point:
    """One entry of an overview and the sessions it comes from; ``kind`` is an attention's."""

    text: str
    session_ids: tuple[str, ...]
    kind: str = ""


@dataclass(frozen=True)
class Overview:
    """Where a project stands."""

    text: str
    progress: tuple[Point, ...] = ()
    conclusions: tuple[Point, ...] = ()
    attention: tuple[Point, ...] = ()


def summary_from(data: Fields | None) -> Summary | None:
    """The summary in ``data``, or ``None`` when it does not say where the session stands."""
    text = _text(data, SUMMARY_TEXT_CHARS)
    if data is None or not text:
        return None
    return Summary(
        text=text,
        progress=tuple(said for said, _ in _entries(data, "progress", SUMMARY_PROGRESS)),
        conclusions=tuple(said for said, _ in _entries(data, "conclusions", SUMMARY_CONCLUSIONS)),
        attention=tuple(
            Attention(_kind(fields), said)
            for said, fields in _entries(data, "attention", SUMMARY_ATTENTION)
        ),
    )


def overview_from(data: Fields | None, labels: Mapping[str, str]) -> Overview | None:
    """The overview in ``data``, its session labels turned back into ids, or ``None``."""
    text = _text(data, OVERVIEW_TEXT_CHARS)
    if data is None or not text:
        return None

    def points(name: str, *, kinds: bool = False) -> tuple[Point, ...]:
        return tuple(
            Point(said, _sessions(fields, labels), _kind(fields) if kinds else "")
            for said, fields in _entries(data, name, OVERVIEW_ENTRIES)
        )

    return Overview(
        text, points("progress"), points("conclusions"), points("attention", kinds=True)
    )


def overview_of(source: Source) -> Overview:
    """A project with one summarized session stands where that session stands."""
    summary, only = source.summary, (source.session_id,)
    return Overview(
        text=summary.text,
        progress=tuple(Point(text, only) for text in summary.progress),
        conclusions=tuple(Point(text, only) for text in summary.conclusions),
        attention=tuple(Point(item.text, only, item.kind) for item in summary.attention),
    )


def _text(data: Fields | None, limit: int) -> str:
    text = None if data is None else data.get("text")
    return untrusted(text, limit) if isinstance(text, str) else ""


def _entries(data: Fields, name: str, most: int) -> list[tuple[str, Fields]]:
    """The usable entries of one list, each with its cleaned text, a repeated one once.

    An entry is an object with a ``text``, or, where a model was that brief, the text alone.
    """
    found = data.get(name)
    kept: dict[str, tuple[str, Fields]] = {}
    for item in found if isinstance(found, list) else ():
        fields = item if isinstance(item, Mapping) else {"text": item}
        said = _text(fields, ENTRY_CHARS)
        if said and len(kept) < most:
            kept.setdefault(said.casefold(), (said, fields))
    return list(kept.values())


def _kind(fields: Fields) -> str:
    """The entry's kind; under one the model made up it still needs attention, as a risk."""
    kind = fields.get("kind")
    return kind if isinstance(kind, str) and kind in KINDS else RISK


def _sessions(fields: Fields, labels: Mapping[str, str]) -> tuple[str, ...]:
    """The ids behind an entry's labels, each once; a label that was not given is left out."""
    named = fields.get("sessions")
    found: Sequence[Any] = named if isinstance(named, list) else ()
    known = [labels[label] for label in found if isinstance(label, str) and label in labels]
    return tuple(dict.fromkeys(known))
