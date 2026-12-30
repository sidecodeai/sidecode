"""The answers the gateway keeps, in memory alone: the last one of each session (A83).

An answer is good for the state it was made in. That is told by the sequence numbers: the one the
index had when the history was read, and the highest one read, which is ahead of it while a frame
is still on its way. Whoever asks between the two asks about the same state.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace

from .limits import HELD_MAX
from .outcome import Suggestion


@dataclass(frozen=True)
class Wanted:
    """One session in one state, and whose it is."""

    session_id: str
    device_id: str
    username: str
    #: The session's last event as the index had it.
    last_seq: int


@dataclass(frozen=True)
class _Held:
    wanted: Wanted
    #: The last event the answer was made from.
    read_seq: int
    suggestion: Suggestion

    def answers(self, last_seq: int) -> bool:
        return self.wanted.last_seq <= last_seq <= max(self.wanted.last_seq, self.read_seq)


class HeldAnswers:
    def __init__(self, limit: int = HELD_MAX) -> None:
        self._limit = limit
        self._held: OrderedDict[str, _Held] = OrderedDict()

    def __len__(self) -> int:
        return len(self._held)

    def get(self, wanted: Wanted) -> Suggestion | None:
        """The answer for the state asked about, if it is the one held."""
        if not self.answers(wanted.session_id, wanted.last_seq):
            return None
        self._held.move_to_end(wanted.session_id)
        return self._held[wanted.session_id].suggestion

    def answers(self, session_id: str, last_seq: int) -> bool:
        held = self._held.get(session_id)
        return held is not None and held.answers(last_seq)

    def of_device(self, device_id: str) -> list[str]:
        """The device's sessions that have an answer."""
        return [key for key, held in self._held.items() if held.wanted.device_id == device_id]

    def same(self, wanted: Wanted, read_seq: int) -> Suggestion | None:
        """The answer held for a session whose conversation ends where it did, although its number
        went on, which then answers for the new number too."""
        held = self._held.get(wanted.session_id)
        if held is None or held.read_seq != read_seq:
            return None
        self._held[wanted.session_id] = replace(held, wanted=wanted)
        self._held.move_to_end(wanted.session_id)
        return held.suggestion

    def put(self, wanted: Wanted, read_seq: int, suggestion: Suggestion) -> None:
        self._held[wanted.session_id] = _Held(wanted, read_seq, suggestion)
        self._held.move_to_end(wanted.session_id)
        while len(self._held) > self._limit:
            self._held.popitem(last=False)

    def forget(self, session_id: str) -> None:
        self._held.pop(session_id, None)

    def drop(self, matches: Callable[[Wanted], bool]) -> None:
        for session_id, held in list(self._held.items()):
            if matches(held.wanted):
                del self._held[session_id]
