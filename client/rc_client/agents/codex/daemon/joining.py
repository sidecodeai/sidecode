"""Having the last client's sessions catch up with their threads (A86).

Codex went on with these threads while no client was there. It may be too busy to let one in, or be
putting the thread away, so each is asked for again until it is there, or until a turn nobody could
reach for so long is better given up. Each has a task of its own: a thread that does not answer
holds up no other, and nothing else waits for any of them.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from ....errors import RcError
from ....logging_setup import logger
from .session import CodexDaemonSession, archived_refusal

log = logger("rc_client.codex.daemon.joining")

# How long a thread is asked for.
JOIN_WITHIN = 150.0
# How long the wait for the next time is, doubling to the last.
WAIT_FIRST = 0.5
WAIT_LAST = 5.0


class Joinings:
    """The runners that are catching up."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[None]] = set()

    def begin(self, runner: CodexDaemonSession, gone: Callable[[], Awaitable[None]]) -> None:
        """Have a runner catch up; `gone` is called when Codex does not let it into the thread."""
        task = asyncio.create_task(_join(runner, gone), name="codex-joining")
        runner.joining = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def stop(self) -> None:
        """Leave what is not done to the next client."""
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _join(runner: CodexDaemonSession, gone: Callable[[], Awaitable[None]]) -> None:
    deadline = time.monotonic() + JOIN_WITHIN
    wait = WAIT_FIRST
    while True:
        try:
            await runner.catch_up()
            return
        except Exception as exc:
            refusal = exc.message if isinstance(exc, RcError) else type(exc).__name__
        if archived_refusal(refusal) or time.monotonic() + wait > deadline:
            break
        log.info("could not join a codex thread yet", error=refusal[:200])
        await asyncio.sleep(wait)
        wait = min(wait * 2, WAIT_LAST)
    log.info("a codex thread the last client followed is not to be had", error=refusal[:200])
    await gone()
