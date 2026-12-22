"""Real child processes for the tests of helpers and closes, and what became of them.

The children are `sh`, `yes`, `head`, `cat` and `sleep`, which every machine that runs the suite
has: what is tested is how asyncio and the operating system behave when a process does not do as
it should, and a fake process would only behave as its author expects.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import subprocess
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

# How long a test waits for what should happen at once. Only something that hangs gets there.
SOON = 10.0
# A script that exits and leaves a process behind, which holds its output open; `left_behind`
# ends that one. `$1` is the file its id is noted in.
LEAVES_ONE_BEHIND = 'sleep 30 & echo $! > "$1"'


def watch_children(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[bytes]]:
    """Every child process started from here on, in order; asyncio starts them all this way."""
    started: list[subprocess.Popen[bytes]] = []

    class Watched(subprocess.Popen[bytes]):
        def __init__(self, *args: Any, **options: Any) -> None:
            super().__init__(*args, **options)
            started.append(self)

    monkeypatch.setattr(subprocess, "Popen", Watched)
    return started


def let_go(child: subprocess.Popen[bytes]) -> bool:
    """Whether nothing is left of a child here: it has ended, is no zombie, and has no open pipe."""
    if child.returncode is None:
        return False
    with contextlib.suppress(ProcessLookupError):
        os.kill(child.pid, 0)
        return False
    return all(pipe is None or pipe.closed for pipe in (child.stdin, child.stdout, child.stderr))


def state(pid: int) -> str:
    """The letter the system gives a process: `T` is stopped, `Z` has ended and is not collected."""
    shown = Path(f"/proc/{pid}/stat")
    if shown.exists():
        return shown.read_text(encoding="utf-8").rsplit(")", 1)[-1].split()[0]
    ps = ["ps", "-o", "stat=", "-p", str(pid)]
    return subprocess.run(ps, capture_output=True, text=True, check=False).stdout[:1]


@contextlib.contextmanager
def left_behind(note: Path) -> Iterator[None]:
    """End the process whose id a script noted, however the test ends."""
    try:
        yield
    finally:
        with contextlib.suppress(OSError, ValueError):
            os.kill(int(note.read_text(encoding="utf-8")), signal.SIGKILL)


@contextlib.asynccontextmanager
async def busy_loop() -> AsyncIterator[None]:
    """Give the event loop other work in every turn, as the daemon's has.

    An idle loop reads a pipe so quickly that the hang these tests are about hardly ever shows.
    """

    async def work() -> None:
        while True:
            time.sleep(0.002)
            await asyncio.sleep(0)

    task = asyncio.create_task(work())
    try:
        yield
    finally:
        task.cancel()


async def promptly[T](work: Awaitable[T]) -> T:
    """What `work` answers or raises; a test that is still waiting after `SOON` seconds fails.

    `asyncio.wait_for` would not do: its `TimeoutError` looks like the one a helper raises.
    """
    task = asyncio.ensure_future(work)
    await asyncio.wait({task}, timeout=SOON)
    if not task.done():
        task.cancel()
        pytest.fail(f"still waiting after {SOON:.0f} seconds")
    return task.result()


async def until(condition: Callable[[], bool]) -> None:
    """Wait for something that should happen at once; the test fails when it does not."""

    async def met() -> None:
        while not condition():
            await asyncio.sleep(0.005)

    await promptly(met())
