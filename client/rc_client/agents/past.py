"""An agent's sessions on this computer, the old ones too, as the apps page through them (A81).

The session list has what was used in the last days. What an agent keeps beyond that is read from
its own records when somebody asks: a page at a time, the most recently used first, with nothing
started and nothing sent to it. Each agent's package says how its records are read; what a page is,
what a request asks for and how a title is written are the same for all, and are here.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from ..attachments import without_paths
from ..errors import RcError
from .base import Emit
from .roster import one_line

# The longest title a past session is given with; the list's own are shorter (`models.MAX_TITLE`).
MAX_TITLE = 200
# How long one page may take to read. What is left is for the next one, so a search through years
# of sessions answers bit by bit instead of running into the app's own limit.
PAGE_TIME = 4.0
BAD_CURSOR = "the cursor is not one of this request's"


@dataclass(frozen=True, slots=True)
class PastSession:
    """One session as the agent's own records describe it; times in milliseconds."""

    session_id: str
    cwd: str
    title: str
    updated_at: int
    created_at: int | None = None
    branch: str | None = None
    # Whether a person gave it the title, which then no title of the agent's replaces.
    named: bool = False


@dataclass(frozen=True, slots=True)
class PastQuery:
    """What one page is asked for."""

    limit: int
    # The words that must each stand in the title or in the folder's path, folded.
    words: tuple[str, ...] = ()
    cwd: str | None = None
    # Where the page before ended, in the agent's own terms; None for the first page.
    after: Any = None
    # The names persons gave to sessions of the list, which outrank what the records say.
    names: Mapping[str, str] = field(default_factory=dict)

    def pick(self, found: PastSession) -> PastSession | None:
        """The session as the page has it, or None when the request does not ask for it."""
        name = self.names.get(found.session_id)
        if name:
            found = replace(found, title=name, named=True)
        if self.cwd is not None and found.cwd != self.cwd:
            return None
        title, folder = folded(found.title), folded(found.cwd)
        return found if all(word in title or word in folder for word in self.words) else None


@dataclass(slots=True)
class PastPage:
    sessions: list[PastSession]
    # Where the next page goes on, for its `PastQuery.after`; None when this was the last.
    next: Any = None


@dataclass(slots=True)
class OpenedSession:
    """One past session with all that the list keeps of it."""

    past: PastSession
    # Its history, oldest first, each row with the `ts` it was written at.
    events: list[Emit] = field(default_factory=list)
    settings: dict[str, str] = field(default_factory=dict)
    # The file its rows come from and how far it has been read, where there is one. What somebody
    # writes there later is read on from that mark.
    path: str | None = None
    offset: int | None = None
    # The highest of Grok's event numbers among the rows read (`grok/cursor.py`).
    cursor: int | None = None
    # The last of Codex's items among them (`codex/item_mark.py`).
    last_item: str | None = None


def folded(text: str) -> str:
    """Text as two spellings of it compare: whatever the case, and however accents are kept."""
    return unicodedata.normalize("NFC", text).casefold()


def title_line(text: str) -> str:
    """A title as a page has it: one line, at most `MAX_TITLE` characters, no attachment's path."""
    return one_line(without_paths(text), MAX_TITLE)


def first_words(text: str) -> str:
    """A title made of a first message; a slash command says nothing of what a session is about."""
    return "" if text.strip().startswith("/") else title_line(text)


def moment(value: Any) -> int | None:
    """The time a record carries, in milliseconds: ISO 8601, or a number of seconds or more."""
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        zoned = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        return int(zoned.timestamp() * 1000)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if value <= 0 or not math.isfinite(value):
        return None
    # Ten digits are seconds until the year 2286, and thirteen are milliseconds.
    return int(value if value >= 1e11 else value * 1000)


def bad_cursor() -> RcError:
    return RcError("bad_request", BAD_CURSOR)


def page_of(sessions: Iterable[PastSession], query: PastQuery) -> PastPage:
    """One page of sessions that are all in memory already."""

    def place(session: PastSession) -> tuple[int, str]:
        return (session.updated_at, session.session_id)

    after = marker(query.after)
    waiting = sorted(sessions, key=place, reverse=True)
    found: list[PastSession] = []
    last: list[Any] | None = None
    for session in waiting:
        if after is not None and place(session) >= after:
            continue
        taken = query.pick(session)
        if taken is None:
            continue
        if len(found) == query.limit:
            return PastPage(found, last)
        found.append(taken)
        last = list(place(session))
    return PastPage(found)


def marker(after: Any) -> tuple[int, str] | None:
    """The time and the name a page ended at, as `page_of` and the files' pages note it."""
    if after is None:
        return None
    if (
        isinstance(after, list)
        and len(after) == 2
        and isinstance(after[0], int)
        and isinstance(after[1], str)
    ):
        return after[0], after[1]
    raise bad_cursor()
