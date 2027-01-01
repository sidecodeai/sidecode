"""How much of each item of a thread has been told.

Codex says when an item begins and when it ends. A client that comes back to a thread is told both
again: the listing it catches up from names items whose end the apps have, and Codex says once more
of everything under way that it began, with what it has come to. Nothing is told a second time.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

# How many ended items are remembered. A look back at the thread stops at the first one it meets.
ENDED = 64
# How many of those that have begun: a command may run for days after the turn that started it.
UNDER_WAY = 64


class Standing:
    """The items of one thread that are under way, and the last ones that ended."""

    def __init__(self) -> None:
        self._ended: deque[str] = deque(maxlen=ENDED)
        self._under_way: dict[str, None] = {}
        self._told_again: frozenset[str] = frozenset()

    @property
    def ended(self) -> tuple[str, ...]:
        """Those that ended, the latest last."""
        return tuple(self._ended)

    @property
    def under_way(self) -> tuple[str, ...]:
        """Those that have begun, the latest last."""
        return tuple(self._under_way)

    def has_ended(self, item_id: str) -> bool:
        return bool(item_id) and item_id in self._ended

    def is_told_again(self, item_id: str) -> bool:
        """Whether the beginning of an item is no news, because the client came back to it."""
        return item_id in self._told_again and item_id in self._under_way

    def begins(self, item_id: str) -> None:
        if not item_id:
            return
        self._under_way[item_id] = None
        if len(self._under_way) > UNDER_WAY:
            del self._under_way[next(iter(self._under_way))]

    def ends(self, item_id: str) -> None:
        if not item_id:
            return
        self._under_way.pop(item_id, None)
        self._ended.append(item_id)

    def take_up(self, ended: Iterable[str], under_way: Iterable[str]) -> None:
        """Know what the last client had told (A86)."""
        self._ended.extend(ended)
        self._under_way = dict.fromkeys(under_way)
        self.came_back()

    def came_back(self) -> None:
        """The client is back in the thread: Codex tells it once more of what is under way."""
        self._told_again = frozenset(self._under_way)
