"""The requests each app's socket has waiting (A83): only so many, and none once it is closed."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from functools import partial
from typing import Any

from .limits import WAITING_PER_CONNECTION


class Waiting:
    def __init__(self, limit: int = WAITING_PER_CONNECTION) -> None:
        self._limit = limit
        #: The tasks of each connection that has any, by its id.
        self._tasks: dict[str, set[asyncio.Task[None]]] = {}

    def __len__(self) -> int:
        return sum(map(len, self._tasks.values()))

    def full(self, connection_id: str) -> bool:
        return len(self._tasks.get(connection_id, ())) >= self._limit

    def begin(self, connection_id: str, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._tasks.setdefault(connection_id, set()).add(task)
        task.add_done_callback(partial(self._over, connection_id))

    def _over(self, connection_id: str, task: asyncio.Task[None]) -> None:
        tasks = self._tasks.get(connection_id, set())
        tasks.discard(task)
        if not tasks:
            self._tasks.pop(connection_id, None)

    def end(self, connection_id: str) -> None:
        for task in self._tasks.get(connection_id, ()):
            task.cancel()

    async def stop(self) -> None:
        tasks = [task for held in self._tasks.values() for task in held]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
