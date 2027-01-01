"""Reading the newest part of a conversation from the device, back to the person's last words (A83).

An agent can work through hundreds of events on one message. The newest page then holds none of the
person's words, and nobody can tell from it what they want next, nor in which language they write.
So older pages are read until one has a message of theirs, at most ``HISTORY_PAGES`` together. What
is older only helps: when it cannot be had, or comes too late, what was read is enough to go on.
"""

from __future__ import annotations

from time import monotonic

from ..board.history import Ask, read_page
from ..board.window import Event, is_person_message, seq_of
from .limits import HISTORY_EVENTS, HISTORY_PAGES, HISTORY_SECONDS, OLDER_SECONDS


async def read_newest(ask: Ask, device_id: str, session_id: str) -> tuple[list[Event], bool] | None:
    """The events read and whether they go back to the session's start, or ``None`` when the device
    did not give even the newest page."""
    until = monotonic() + HISTORY_SECONDS
    page = await read_page(
        ask, device_id, session_id, {}, limit=HISTORY_EVENTS, seconds=HISTORY_SECONDS
    )
    if page is None:
        return None
    events, has_more = page
    for _ in range(HISTORY_PAGES - 1):
        left = until - monotonic()
        if left <= 0 or not has_more or not events or any(map(is_person_message, events)):
            break
        older = await read_page(
            ask,
            device_id,
            session_id,
            {"before_seq": min(map(seq_of, events))},
            limit=HISTORY_EVENTS,
            seconds=min(OLDER_SECONDS, left),
        )
        if older is None or not older[0]:
            break
        events, has_more = [*older[0], *events], older[1]
    return events, not has_more
