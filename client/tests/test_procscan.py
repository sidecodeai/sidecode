"""What the process scans tell, and failing closed when they cannot be read."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import UTC, datetime

import pytest

from rc_client import procscan
from rc_client.procscan import Proc

# A real `lsof -n -P -w -p … -F pftn` report from a Mac, trimmed: a Codex TUI
# with its working directory, a mapped executable, its terminal and a rollout it
# writes itself, then the shared daemon with nothing but a working directory.
CAPTURED = """p97125
fcwd
tDIR
n/Users/me/dev/remote-control
ftxt
tREG
n/Users/me/.codex/packages/standalone/releases/0.154.0/bin/codex
f0
tCHR
n/dev/ttys002
f74
tREG
n/Users/me/.codex/sessions/2026/09/12/rollout-2026-09-12T03-27-20.jsonl
p92162
fcwd
tDIR
n/
"""


async def test_open_paths_reads_a_captured_lsof_report(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(procscan, "IS_LINUX", False)

    async def fake_run(*args: str, timeout: float = procscan.SCAN_TIMEOUT) -> tuple[int, str]:
        return 0, CAPTURED

    monkeypatch.setattr(procscan, "_run", fake_run)
    found, complete = await procscan.process_open_paths([97125, 92162])

    assert complete is True
    tui = found[97125]
    assert tui.cwd == "/Users/me/dev/remote-control"
    # The terminal is not a file, and the working directory is not one either.
    assert tui.files == (
        "/Users/me/.codex/packages/standalone/releases/0.154.0/bin/codex",
        "/Users/me/.codex/sessions/2026/09/12/rollout-2026-09-12T03-27-20.jsonl",
    )
    assert found[92162] == procscan.OpenPaths(cwd="/", files=())


async def test_open_paths_fails_closed_when_lsof_does_not_finish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(procscan, "IS_LINUX", False)

    async def timed_out(*args: str, timeout: float = procscan.SCAN_TIMEOUT) -> tuple[int, str]:
        return 124, ""

    monkeypatch.setattr(procscan, "_run", timed_out)
    assert await procscan.process_open_paths([97125]) == ({}, False)
    # Nothing to ask about is a complete answer, not an unknown one.
    assert await procscan.process_open_paths([]) == ({}, True)


async def test_a_process_tells_when_it_was_started() -> None:
    """The real scan of this system, over a process of the test's own."""
    before = time.time()
    with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as child:
        after = time.time()
        scan = await procscan.scan_processes()
        assert child.stdin is not None
        child.stdin.close()
    [proc] = [proc for proc in scan.procs if proc.pid == child.pid]
    started = procscan.started_at(proc)
    assert started is not None
    assert (before - 3) * 1000 < started <= after * 1000


@pytest.mark.parametrize(
    "start, at",
    [
        ("Tue Dec 22 19:17:33 2026", datetime(2026, 12, 22, 19, 17, 33, tzinfo=UTC)),
        ("Tue Dec 1 09:05:01 2026", datetime(2026, 12, 1, 9, 5, 1, tzinfo=UTC)),
        ("s", None),
        ("", None),
    ],
)
def test_a_start_time_is_read_as_ps_prints_it(
    monkeypatch: pytest.MonkeyPatch, start: str, at: datetime | None
) -> None:
    monkeypatch.setattr(procscan, "IS_LINUX", False)
    proc = Proc(pid=7, ppid=1, start=start, command="codex")
    assert procscan.started_at(proc) == (at and at.timestamp() * 1000)


def test_a_start_time_is_counted_from_the_boot_on_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = os.sysconf("SC_CLK_TCK")
    monkeypatch.setattr(procscan, "IS_LINUX", True)
    monkeypatch.setattr(procscan, "_linux_boot", lambda: 1_797_900_000)
    proc = Proc(pid=7, ppid=1, start=str(90 * ticks + ticks // 2), command="codex")
    assert procscan.started_at(proc) == 1_797_900_090_000
    assert procscan.started_at(Proc(pid=7, ppid=1, start="", command="codex")) is None
    monkeypatch.setattr(procscan, "_linux_boot", lambda: None)
    assert procscan.started_at(proc) is None
