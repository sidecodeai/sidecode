"""Short helper processes, and the end of long-lived ones, without a wait that can last for ever.

asyncio's `Process.wait()` answers only once every pipe of the child has closed. A pipe whose
reader has stopped reading never does: once `communicate()` is cut off by a timeout, output the
helper had still to print fills the stream's buffer, the stream stops reading, and the end of the
pipe is never seen. Killing the helper and then waiting for it therefore hung its caller for good,
and with it whatever loop the caller ran in. Everything the device starts to read an answer from
goes through `run_helper`, and every agent process it ends goes through `end_child`.
"""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass

# How often a child that was told to go is looked at.
POLL = 0.02


@dataclass(frozen=True, slots=True)
class Finished:
    """What a helper left behind: its exit status and what it printed."""

    code: int
    out: bytes
    err: bytes = b""


class _Output(asyncio.SubprocessProtocol):
    """What a helper prints, taken as it comes: no buffer fills up, so the reading never stops."""

    def __init__(self) -> None:
        self.out = bytearray()
        self.err = bytearray()
        # Done once the helper has exited and everything it printed has been read.
        self.whole: asyncio.Future[None] = asyncio.get_running_loop().create_future()

    def pipe_data_received(self, fd: int, data: bytes) -> None:
        (self.err if fd == 2 else self.out).extend(data)

    def pipe_connection_lost(self, fd: int, exc: Exception | None) -> None:
        # Output cut short by a failed read must not pass for all of it. Input the helper did not
        # want says nothing about its output.
        if fd != 0 and exc is not None and not self.whole.done():
            self.whole.set_exception(exc)

    def connection_lost(self, exc: Exception | None) -> None:
        if not self.whole.done():
            self.whole.set_result(None)


_Started = tuple[asyncio.SubprocessTransport, _Output]


async def run_helper(
    *args: str,
    timeout: float,
    env: Mapping[str, str] | None = None,
    cwd: str | None = None,
    stderr: int = subprocess.DEVNULL,
    given: bytes = b"",
) -> Finished:
    """Run one helper to its end and return what it printed.

    `env` is the whole environment, inherited when None. `stderr` is `DEVNULL`, `PIPE` to keep it
    apart in `Finished.err`, or `STDOUT` to fold it into `Finished.out`. `given` is all the helper
    finds on its standard input, which is empty without it.

    Raises `TimeoutError` when the helper is not done within `timeout` seconds, and `OSError` when
    it cannot be started. However this ends, a cancelled caller included, a helper still running is
    killed and its pipes are closed, and nothing waits for either.
    """
    loop = asyncio.get_running_loop()
    # A task of its own, which a cancelled caller leaves to finish: asyncio answers a start that is
    # cut off half way by waiting for the child, and that wait can last for ever too.
    starting = loop.create_task(
        loop.subprocess_exec(
            _Output,
            *args,
            stdin=subprocess.PIPE if given else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=stderr,
            env=env,
            cwd=cwd,
        )
    )
    try:
        transport, output = await asyncio.shield(starting)
        stdin = transport.get_pipe_transport(0)
        if isinstance(stdin, asyncio.WriteTransport):
            stdin.write(given)
            stdin.write_eof()
        # Only the end of the output says it is whole. A process the helper left behind may hold
        # it open, and what was read by then is never taken for the answer.
        async with asyncio.timeout(timeout):
            await output.whole
    finally:
        starting.add_done_callback(_let_go)
    return Finished(transport.get_returncode() or 0, bytes(output.out), bytes(output.err))


def _let_go(starting: asyncio.Task[_Started]) -> None:
    if not starting.cancelled() and starting.exception() is None:
        _close(starting.result()[0])


def _close(transport: asyncio.SubprocessTransport) -> None:
    """Close a child's pipes and kill it if it still runs; asyncio reaps it without being asked."""
    stdin = transport.get_pipe_transport(0)
    # Input the child never read is dropped: a pipe that still has some closes only once it is
    # read, and a process the child left behind may hold the other end and never do it.
    if isinstance(stdin, asyncio.WriteTransport) and stdin.get_write_buffer_size() > 0:
        stdin.abort()
    with contextlib.suppress(PermissionError):
        transport.close()


async def end_child(process: asyncio.subprocess.Process, *, grace: float = 5.0) -> None:
    """Ask a long-lived child to go, kill it when it has not within `grace`, and let go of it.

    Returns within twice `grace` whatever the child, or a process it left behind that holds its
    pipes, does.
    """
    try:
        # It may go between the look at it and the signal. One known to have gone is never
        # signalled: its pid may be another process's by now.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            if process.returncode is None:
                process.terminate()
            if not await exited(process, grace):
                process.kill()
                await exited(process, grace)
    finally:
        # `Process` has no way of its own to close what the child printed into.
        transport = getattr(process, "_transport", None)
        if transport is not None:
            _close(transport)


async def exited(process: asyncio.subprocess.Process, within: float) -> bool:
    """Whether the child exits within that many seconds, whoever still holds its pipes."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while process.returncode is None and loop.time() < deadline:
        await asyncio.sleep(POLL)
    return process.returncode is not None
