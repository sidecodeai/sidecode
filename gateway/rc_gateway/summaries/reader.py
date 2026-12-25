"""A session's history read forwards, in parts one model call can take (A74).

Pages come in ``seq`` order from the cursor on, and a page may render to more than one call takes
or to nothing at all, so the parts are cut from what was read, not from the pages: each part is the
longest run of events, from the first that waits, whose text fits. Its cursor is that of its last
event, so nothing is left out and nothing comes twice. A block that changed is stored once, under
its newest ``seq``; when its older version still waits here, the newer one replaces it.

What is rendered, and how, is the task board's (``board/window.py``): thinking and the events of
subagents say nothing there, so they are not even kept here.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from ..board.window import Event, seq_of, transcript
from .limits import CHUNK_CHARS, PAGES_PER_CHUNK


@dataclass(frozen=True)
class Page:
    events: Sequence[Event]
    has_more: bool
    #: The session's indexed `last_seq` just before the page was asked for.
    last_seq: int


#: The page after a `seq`, or ``None`` when the computer could not give it.
ReadPage = Callable[[int], Awaitable[Page | None]]


@dataclass(frozen=True)
class Part:
    #: What the model reads; empty when the events say nothing.
    text: str
    #: The cursor once the part is dealt with.
    through_seq: int
    #: The session's indexed `last_seq` when this part ends its history; ``None`` before that.
    checked_seq: int | None


class Reader:
    def __init__(self, read_page: ReadPage, after_seq: int) -> None:
        self._read_page = read_page
        #: The highest `seq` read, and the cursor of the last part handed out.
        self._read_to = after_seq
        self._handed_to = after_seq
        #: Events read and not handed out yet, by `seq`.
        self._waiting: list[Event] = []
        self._end: int | None = None

    async def part(self) -> Part | None:
        """The next part, or ``None`` when the computer did not give what comes next.

        What was read before a page that could not be had is still handed out, so a history with
        one unreadable page is read up to it.
        """
        text = await asyncio.to_thread(transcript, self._waiting)
        for _ in range(PAGES_PER_CHUNK):
            if self._end is not None or len(text) > CHUNK_CHARS:
                break
            if not await self._read_on():
                if self._read_to == self._handed_to:
                    return None
                break
            text = await asyncio.to_thread(transcript, self._waiting)
        if len(text) > CHUNK_CHARS:
            count, text = await asyncio.to_thread(_longest, self._waiting)
            taken, self._waiting = self._waiting[:count], self._waiting[count:]
            self._handed_to = seq_of(taken[-1])
            return Part(text, self._handed_to, None)
        self._waiting = []
        self._handed_to = self._read_to
        return Part(text, self._handed_to, self._end)

    async def _read_on(self) -> bool:
        """Read one more page behind what waits; False when it could not be had."""
        page = await self._read_page(self._read_to)
        if page is None:
            return False
        found = sorted((e for e in page.events if seq_of(e) > self._read_to), key=seq_of)
        if page.has_more and not found:
            # More is promised and nothing new given: asked again, it would answer the same.
            return False
        newer = {_block(event) for event in found}
        self._waiting = [e for e in self._waiting if _block(e) is None or _block(e) not in newer]
        self._waiting.extend(event for event in found if _speaks(event))
        if found:
            self._read_to = seq_of(found[-1])
        if not page.has_more:
            self._end = page.last_seq
        return True


def _longest(events: Sequence[Event]) -> tuple[int, str]:
    """How many events from the first fit one call, at least one, and their text.

    ``events`` as a whole do not fit. The length does not grow with every event (an agent's last
    word is given more room than the ones before it), so every count is tried by rendering it.
    """
    fits, too_many = 1, len(events)
    text = transcript(events[:1])
    while too_many - fits > 1:
        middle = (fits + too_many) // 2
        tried = transcript(events[:middle])
        if len(tried) <= CHUNK_CHARS:
            fits, text = middle, tried
        else:
            too_many = middle
    return fits, text


def _block(event: Event) -> str | None:
    block = event.get("block_id")
    return block if isinstance(block, str) else None


def _speaks(event: Event) -> bool:
    return not event.get("parent_block_id") and event.get("kind") != "thinking"
