"""One suggestion being made for each session, whoever asks for it (A83).

A flight is nobody's own: an app that goes away does not end it for the others. What takes the
account's permission or the session away ends it, and then everybody who waits is told why.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from functools import partial
from typing import Any

from .held import Wanted
from .outcome import MODEL_FAILED, Suggestion, without


@dataclass(eq=False)
class Flight:
    wanted: Wanted
    task: asyncio.Task[Suggestion]
    #: Why it was ended, for those who wait for it.
    ended: str = MODEL_FAILED

    async def answer(self) -> Suggestion:
        """What came of it. A waiter that is cancelled leaves it flying."""
        await asyncio.wait({self.task})
        return without(self.ended) if self.task.cancelled() else self.task.result()


class Flights:
    def __init__(self) -> None:
        self._flights: dict[str, Flight] = {}
        #: Every task not over yet, the ended ones too, for the stop to wait for.
        self._tasks: set[asyncio.Task[Suggestion]] = set()

    def get(self, session_id: str) -> Flight | None:
        return self._flights.get(session_id)

    def begin(self, wanted: Wanted, work: Coroutine[Any, Any, Suggestion]) -> Flight:
        flight = Flight(wanted, asyncio.create_task(work))
        self._flights[wanted.session_id] = flight
        self._tasks.add(flight.task)
        flight.task.add_done_callback(partial(self._landed, flight))
        return flight

    def _landed(self, flight: Flight, task: asyncio.Task[Suggestion]) -> None:
        self._tasks.discard(task)
        if self._flights.get(flight.wanted.session_id) is flight:
            del self._flights[flight.wanted.session_id]

    def end(self, matches: Callable[[Wanted], bool], reason: str) -> None:
        for session_id, flight in list(self._flights.items()):
            if matches(flight.wanted):
                del self._flights[session_id]
                flight.ended = reason
                flight.task.cancel()

    async def stop(self) -> None:
        self.end(lambda _: True, MODEL_FAILED)
        await asyncio.gather(*self._tasks, return_exceptions=True)
