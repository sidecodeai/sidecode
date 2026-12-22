"""One round of a loop that has to go on for as long as the device runs.

The device keeps itself current with loops: a look at every terminal, a tick of each agent's own
service, a new detection. A loop that waits on its round directly ends without a word when the
round never comes back, and when a cancellation reaches it from something the round was waiting
for instead of from whoever stops the loop. Two of them ended so, and for days nothing noticed
that a terminal had closed. So a round is a task of its own, which the loop only waits for:
whatever becomes of it, the next one comes, and only stopping the loop itself ends the loop.

A thread is what giving a round up does not end. File work that may never return is done with
`own_thread`, so that a read that hangs costs one thread and not one more with every round.
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .logging_setup import ContextLogger

# How long a round may go on before it is given up, or before one that cannot be is reported. A
# terminal scan can take minutes, so what gets here is a round that would never end: a safety net,
# not a time to tune.
ROUND_LIMIT = 600.0
# How long a round that was cancelled has to put its things away before it is left to itself.
UNWIND = 30.0
# The one thread each kind of file work has, by the name of the kind: `own_thread`.
_THREADS: dict[str, ThreadPoolExecutor] = {}


async def run_round[T](
    step: Callable[[], Awaitable[T]],
    log: ContextLogger,
    failure: str,
    *,
    limit: float | None,
    part: Callable[[], str] | None = None,
    **context: Any,
) -> T | None:
    """Run one round of the calling task's loop: its answer, or None when it came to nothing.

    A round that raises is logged as `failure`, with `context`, and so is one cancelled by
    something it waited for. One still going after `limit` seconds is given up: it is cancelled,
    and logged with the loop, by its task's name, and the `part` the round was in. `limit` is None
    for a round that cannot be cut off without losing or repeating something: after `ROUND_LIMIT`
    it is logged the same way, once, and waited for all the same. Cancelling the calling task
    cancels the round, and is the only thing that raises here.
    """
    caller = asyncio.current_task()
    assert caller is not None
    name = caller.get_name()
    current = asyncio.create_task(_begin(step), name=f"{name}-round")
    seconds = ROUND_LIMIT if limit is None else limit

    def overdue(what_now: str) -> None:
        where = {} if part is None else {"part": part()}
        log.warning(what_now, loop=name, seconds=seconds, **where, **context)

    try:
        await asyncio.wait({current}, timeout=seconds)
        if limit is None and not current.done():
            overdue("a round is taking too long and is still waited for")
            await asyncio.wait({current})
    except asyncio.CancelledError:
        await _cut_off(current, log, failure, context)
        raise
    if not current.done():
        overdue("a round took too long and was given up")
        await _cut_off(current, log, failure, context)
        return None
    try:
        return current.result()
    except (Exception, asyncio.CancelledError):
        log.exception(failure, **context)
        return None


async def _begin[T](step: Callable[[], Awaitable[T]]) -> T:
    # Called inside the round's task, so a step that raises before it waits for anything fails
    # its round like any other.
    return await step()


async def _cut_off(
    current: asyncio.Task[Any], log: ContextLogger, failure: str, context: dict[str, Any]
) -> None:
    """Cancel a round and give it `UNWIND` to put its things away.

    One that raises something of its own is logged as `failure` whenever it does: it may have
    failed before it was cancelled, or fail after it was left to itself, and nobody waits for it.
    """

    def ended(task: asyncio.Task[Any]) -> None:
        exc = None if task.cancelled() else task.exception()
        if exc is not None:
            log.error(failure, error=f"{type(exc).__name__}: {exc}", **context)

    current.cancel()
    current.add_done_callback(ended)
    await asyncio.wait({current}, timeout=UNWIND)


async def own_thread[**P, T](
    kind: str, work: Callable[P, T], *args: P.args, **kwargs: P.kwargs
) -> T:
    """`asyncio.to_thread` for file work that may never return, on the one thread `kind` has.

    A read of a dead network mount, or of a process stuck in the kernel, goes on in its thread
    after its round was given up. On the threads everything shares, name lookups included, each
    later round would leave one more behind, until none was left for anything. Here the next work
    of the same kind waits behind the read that hangs, and nothing else does.
    """
    thread = _THREADS.get(kind)
    if thread is None:
        thread = _THREADS[kind] = ThreadPoolExecutor(1, thread_name_prefix=kind)
    call = functools.partial(work, *args, **kwargs)
    return await asyncio.get_running_loop().run_in_executor(thread, call)
