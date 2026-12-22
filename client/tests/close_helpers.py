"""What the tests of Close share: the machine it looks at, and processes it may end (A61, A72)."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from rc_client import procscan
from rc_client.channel.shim import CHANNEL_FLAG, CHANNEL_VALUE
from rc_client.procscan import Proc, Scan

# What a CLI wedged on its terminal does with a signal that can be ignored: nothing.
DEAF = "trap '' TERM HUP INT\necho ready\nwhile :; do sleep 0.1; done\n"
UNREADABLE = Scan(procs=[], complete=False)


@pytest.fixture(autouse=True)
def only_own_processes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail a test that signals a process it did not start.

    These tests fake the process table, and a made-up pid can be somebody's process on the
    machine they run on. A module has this fixture by importing it.
    """
    kill = os.kill

    def guarded(pid: int, number: int) -> None:
        # Signal 0 is only a look at whether the process is there.
        if number and _is_somebody_else_s(pid):
            pytest.fail(f"signal {int(number)} was sent to {pid}, which is no process of this test")
        kill(pid, number)

    monkeypatch.setattr(os, "kill", guarded)


def _is_somebody_else_s(pid: int) -> bool:
    """Whether there is such a process, and not of this run's group, which every child is in."""
    try:
        return os.getpgid(pid) != os.getpgrp()
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def signals_sent(
    monkeypatch: pytest.MonkeyPatch, withheld: frozenset[int] = frozenset()
) -> list[tuple[int, int]]:
    """Every signal sent from here on, in order, `withheld` ones noted and not delivered."""
    sent: list[tuple[int, int]] = []
    kill = os.kill

    def noted(pid: int, number: int) -> None:
        if number:
            sent.append((pid, int(number)))
        if number not in withheld:
            kill(pid, number)

    monkeypatch.setattr(os, "kill", noted)
    return sent


def machine(monkeypatch: pytest.MonkeyPatch, *looks: list[Proc] | Scan) -> None:
    """The process table each look finds, in order; the last one stands for every later look."""
    tables = [look if isinstance(look, Scan) else Scan(procs=look, complete=True) for look in looks]

    async def look() -> Scan:
        return tables.pop(0) if len(tables) > 1 else tables[0]

    monkeypatch.setattr(procscan, "scan_processes", look)
    monkeypatch.setattr(procscan, "process_uid", lambda pid: os.getuid())


@contextlib.asynccontextmanager
async def deaf_cli(directory: Path) -> AsyncIterator[asyncio.subprocess.Process]:
    """A process that only SIGKILL ends, with the command line of a CLI the shim started."""
    # Taken now: a test may note what is sent, and withhold it, for as long as it runs.
    kill = os.kill
    script = directory / "deaf.sh"
    script.write_text(DEAF, encoding="utf-8")
    # Under the CLI's own name: a shell that runs a script called `claude` is not Claude Code.
    process = await asyncio.create_subprocess_exec(
        str(directory / "claude"),
        str(script),
        CHANNEL_FLAG,
        CHANNEL_VALUE,
        executable="/bin/sh",
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        assert process.stdout is not None
        # From here on its traps are set.
        assert await process.stdout.readline() == b"ready\n"
        yield process
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                kill(process.pid, signal.SIGKILL)
        await process.wait()
