"""Amendment A72: the device's own pseudo-terminals whose window is gone.

The proxy the shim runs a CLI in used to stay behind for ever when its window closed on a CLI that
was stuck, and terminals opened before an update go on running the proxy of that time. One without
a terminal, left to the system, and found so for thirty seconds, is ended. The CLI in it is not: its
terminal goes with the proxy, and it leaves by itself as it would without the device. One that is
stopped as its proxy goes, as after `kill -9` on a suspended session, is continued so that it can.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from rc_client import procscan
from rc_client.agents.claude import holders, transcripts
from rc_client.agents.claude.holders import HolderScan
from rc_client.agents.codex import rollouts
from rc_client.channel.paths import pty_module
from rc_client.channel.shim import CHANNEL_FLAG, CHANNEL_VALUE
from rc_client.procscan import Proc, Scan
from rc_client.sessions import hub as hub_module
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions.bindings import TerminalBindings
from rc_client.sessions.mirror import MirrorService
from tests.close_helpers import only_own_processes, signals_sent
from tests.process_helpers import promptly, state, until
from tests.test_close_terminal import cli, stop
from tests.test_session_start import Harness

__all__ = ["only_own_processes"]

PROXY = Proc(
    pid=700,
    ppid=1,
    start="Tue Dec 22 08:00:00 2026",
    command=f"/opt/rc/bin/python3.12 -m {pty_module()} --shim-settings /s.json -- /bin/claude",
    has_tty=False,
)
CLI = Proc(
    pid=800,
    ppid=1,
    start="Tue Dec 22 08:00:01 2026",
    command=f"/bin/claude {CHANNEL_FLAG} {CHANNEL_VALUE}",
)
SHELL = Proc(pid=500, ppid=1, start="s", command="-zsh")
MANAGER = Proc(900, 1, "s", "/usr/lib/systemd/systemd --user", has_tty=False)


async def scan_of(monkeypatch: pytest.MonkeyPatch, *procs: Proc) -> HolderScan:
    """What a holder scan reports when these are all the processes there are."""

    async def scan() -> Scan:
        return Scan(procs=list(procs), complete=True)

    async def cwds(pids: list[int]) -> tuple[dict[int, str], bool]:
        return {}, True

    monkeypatch.setattr(holders, "scan_processes", scan)
    monkeypatch.setattr(holders, "process_cwds", cwds)
    return await holders.scan_holders()


async def found(monkeypatch: pytest.MonkeyPatch, *procs: Proc) -> list[int]:
    """The proxies among these processes that a scan reports as abandoned."""
    return [proxy.pid for proxy in (await scan_of(monkeypatch, *procs)).abandoned]


# ------------------------------------------------------------- which ones they are


@pytest.mark.parametrize(
    "proxy",
    [
        PROXY,
        # A path with spaces, as `ps` prints it, and flags for the interpreter itself.
        replace(PROXY, command=f"/Users/me/My Tools/bin/python -I -m {pty_module()} -- claude"),
        replace(PROXY, command=f"/Python.app/Contents/MacOS/Python -m {pty_module()} -- claude"),
    ],
)
async def test_a_proxy_with_no_terminal_that_was_left_to_the_system_is_abandoned(
    monkeypatch: pytest.MonkeyPatch, proxy: Proc
) -> None:
    assert await found(monkeypatch, SHELL, proxy) == [proxy.pid]


async def test_on_linux_the_person_s_own_systemd_takes_it_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # What a process that shows no command line looks like, which some systems have.
    nameless = Proc(2, 0, "s", "", has_tty=False)
    proxy = replace(PROXY, ppid=MANAGER.pid)
    assert await found(monkeypatch, nameless, MANAGER, proxy) == [PROXY.pid]


@pytest.mark.parametrize(
    "process",
    [
        # Its window is still there.
        replace(PROXY, has_tty=True),
        # What started it is, and may yet do something with it.
        replace(PROXY, ppid=SHELL.pid),
        # Its parent is one the scan did not see.
        replace(PROXY, ppid=501),
        # Another module of the device's, another program, and one that only names the proxy.
        replace(PROXY, command="/opt/rc/bin/python3.12 -m rc_client.cli run"),
        replace(PROXY, command=f"/usr/bin/tail -f {pty_module()}"),
        replace(PROXY, command=f"/usr/bin/python3 -m http.server -m {pty_module()}"),
        replace(PROXY, command=f"/usr/bin/nohup -m {pty_module()}"),
    ],
)
async def test_nothing_else_is(monkeypatch: pytest.MonkeyPatch, process: Proc) -> None:
    assert await found(monkeypatch, SHELL, process) == []


async def test_a_cli_left_to_the_system_has_lost_its_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    other = replace(CLI, pid=801, ppid=MANAGER.pid)
    scan = await scan_of(monkeypatch, SHELL, MANAGER, CLI, other)
    assert scan.orphaned == (CLI, other)


@pytest.mark.parametrize(
    "process",
    [
        # Its proxy is there, or the shell that started it without one.
        replace(CLI, ppid=PROXY.pid),
        replace(CLI, ppid=SHELL.pid),
        # The shim did not start it.
        replace(CLI, command="/bin/claude --resume s-1"),
        # One of Claude Code's own processes, and the proxy itself, which names its CLI's flags.
        replace(CLI, command=f"/bin/claude daemon run {CHANNEL_FLAG} {CHANNEL_VALUE}"),
        replace(PROXY, command=f"{PROXY.command} {CHANNEL_FLAG} {CHANNEL_VALUE}"),
    ],
)
async def test_no_other_process_has(monkeypatch: pytest.MonkeyPatch, process: Proc) -> None:
    assert (await scan_of(monkeypatch, SHELL, process)).orphaned == ()


def test_what_the_hooks_said_leaves_both_in_the_scan(tmp_path: Path) -> None:
    harness = Harness(tmp_path)
    scan = HolderScan(holders=[], complete=True, abandoned=(PROXY,), orphaned=(CLI,))
    refined = TerminalBindings(harness.registry).refine(scan)
    assert (refined.abandoned, refined.orphaned) == ((PROXY,), (CLI,))
    harness.close()


# --------------------------------------------------------------- when they are ended


class Scans:
    """The scans a hub is told of, on a clock of the test's own, and what it has done since."""

    def __init__(self, tmp_path: Path) -> None:
        self.harness = Harness(tmp_path)
        self.hub = self.harness.hub
        self.hub.monotonic = lambda: self.now
        self.now = 500.0
        self.ended: list[int] = []
        self.continued: list[int] = []
        self.can_signal = True

    async def hang_up(self, proxy: Proc) -> bool:
        self.ended.append(proxy.pid)
        return True

    async def wake(self, cli: Proc) -> bool:
        self.continued.append(cli.pid)
        return self.can_signal

    async def find(self, *abandoned: Proc, after: float = 0, complete: bool = True) -> list[int]:
        """One more scan, so many seconds after the last, and every proxy ended up to then."""
        self.now += after
        await self.hub.hang_up_abandoned(HolderScan([], complete, abandoned=abandoned))
        return self.ended

    async def lose(self, *orphaned: Proc) -> list[int]:
        """One more scan that finds these CLIs without a proxy, and all it has continued by then."""
        await self.hub.hang_up_abandoned(HolderScan([], True, orphaned=orphaned))
        return self.continued


@pytest.fixture
def scans(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Scans]:
    made = Scans(tmp_path)
    monkeypatch.setattr(hub_module, "hang_up", made.hang_up)
    monkeypatch.setattr(hub_module, "wake", made.wake)
    yield made
    made.harness.close()


async def test_a_proxy_is_ended_once_it_has_been_abandoned_for_thirty_seconds(scans: Scans) -> None:
    """One whose window has just closed goes by itself, up to sixteen seconds later."""
    assert await scans.find(PROXY) == []
    assert await scans.find(PROXY, after=10) == []
    assert await scans.find(PROXY, after=19.9) == []
    assert await scans.find(PROXY, after=0.1) == [PROXY.pid]


async def test_every_proxy_has_thirty_seconds_of_its_own(scans: Scans) -> None:
    other = replace(PROXY, pid=701)
    await scans.find(PROXY)
    await scans.find(PROXY, other, after=20)
    assert await scans.find(PROXY, other, after=10) == [PROXY.pid]
    assert await scans.find(other, after=20) == [PROXY.pid, other.pid]


async def test_one_that_was_gone_in_between_is_counted_afresh(scans: Scans) -> None:
    await scans.find(PROXY)
    await scans.find(after=15)
    assert await scans.find(PROXY, after=15) == []
    assert await scans.find(PROXY, after=29) == []
    assert await scans.find(PROXY, after=1) == [PROXY.pid]


async def test_a_later_process_with_its_pid_is_counted_afresh(scans: Scans) -> None:
    await scans.find(PROXY)
    assert await scans.find(replace(PROXY, start="Tue Dec 22 08:00:09 2026"), after=40) == []


async def test_a_scan_that_could_not_see_everything_changes_nothing(scans: Scans) -> None:
    await scans.find(PROXY)
    await scans.find(after=15, complete=False)
    assert await scans.find(PROXY, after=25, complete=False) == []
    assert await scans.find(PROXY) == [PROXY.pid]


async def test_a_scan_cut_off_while_it_ends_one_leaves_the_next_all_it_knew(
    scans: Scans, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = replace(PROXY, pid=701)
    begun = asyncio.Event()

    async def never(proxy: Proc) -> bool:
        begun.set()
        return await asyncio.Event().wait()

    await scans.find(PROXY, other)
    with monkeypatch.context() as patched:
        patched.setattr(hub_module, "hang_up", never)
        scan = asyncio.create_task(scans.find(PROXY, other, after=30))
        await asyncio.wait_for(begun.wait(), timeout=10)
        scan.cancel()
        with pytest.raises(asyncio.CancelledError):
            await scan
    assert await scans.find(PROXY, other) == [PROXY.pid, other.pid]


async def test_a_cli_without_a_proxy_is_continued_once(scans: Scans) -> None:
    """It is not stopped any more, and may take its time to leave."""
    assert await scans.lose(CLI) == [CLI.pid]
    assert await scans.lose(CLI) == [CLI.pid]
    later = replace(CLI, start="Tue Dec 22 09:00:00 2026")
    assert await scans.lose(later) == [CLI.pid, later.pid]


async def test_one_that_could_not_be_signalled_is_tried_again(scans: Scans) -> None:
    scans.can_signal = False
    assert len(await scans.lose(CLI)) == 1
    scans.can_signal = True
    assert len(await scans.lose(CLI)) == 2
    assert len(await scans.lose(CLI)) == 2


async def test_the_scan_of_the_terminals_is_what_ends_them(
    scans: Scans, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transcripts, "find_transcript", lambda session_id: None)
    monkeypatch.setattr(transcripts, "discover", lambda *args: [])
    monkeypatch.setattr(rollouts, "discover", lambda *args: [])

    async def scan() -> HolderScan:
        return HolderScan([], True, abandoned=(PROXY,), orphaned=(CLI,))

    monkeypatch.setattr(mirror_module, "scan_holders", scan)
    await scans.harness.attach("s-1")
    mirror = MirrorService(scans.hub)
    await mirror.scan_once()
    assert (scans.ended, scans.continued) == ([], [CLI.pid])
    scans.now += 30
    await mirror.scan_once()
    assert scans.ended == [PROXY.pid]


# --------------------------------------------------------------------- how it is done


@pytest.fixture
async def proxy() -> AsyncIterator[tuple[Proc, asyncio.subprocess.Process]]:
    """A process of this test's own, as the scan would have found it."""
    process = await cli()
    start = await procscan.process_start(process.pid)
    assert start is not None
    yield replace(PROXY, pid=process.pid, start=start), process
    await stop(process)


async def test_the_proxy_is_killed_and_nothing_else_is_signalled(
    proxy: tuple[Proc, asyncio.subprocess.Process], monkeypatch: pytest.MonkeyPatch
) -> None:
    target, process = proxy
    sent = signals_sent(monkeypatch)
    assert await holders.hang_up(target) is True
    assert await process.wait() == -signal.SIGKILL
    assert sent == [(target.pid, signal.SIGKILL)]


@pytest.mark.parametrize("signalled", ["hang_up", "wake"])
@pytest.mark.parametrize("why", ["another process", "another user's"])
async def test_a_process_that_is_not_the_one_found_or_not_ours_is_left_alone(
    proxy: tuple[Proc, asyncio.subprocess.Process],
    monkeypatch: pytest.MonkeyPatch,
    why: str,
    signalled: str,
) -> None:
    target, process = proxy
    if why == "another process":
        target = replace(target, start="Tue Dec 22 08:00:00 2020")
    else:
        monkeypatch.setattr(holders, "process_uid", lambda pid: os.getuid() + 1)
    sent = signals_sent(monkeypatch)
    assert await getattr(holders, signalled)(target) is False
    assert sent == []
    assert process.returncode is None


# A CLI that leaves when it hears that its terminal is gone.
HEARS = "trap 'exit 3' HUP\necho ready\nwhile :; do sleep 0.1; done\n"


async def test_a_cli_that_was_stopped_when_its_proxy_was_killed_leaves_after_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After `kill -9` on a suspended session macOS leaves it like this: hung up, and stopped."""
    harness = Harness(tmp_path)
    process = await asyncio.create_subprocess_exec(
        "sh", "-c", HEARS, stdout=asyncio.subprocess.PIPE
    )
    try:
        assert process.stdout is not None
        assert await promptly(process.stdout.readline()) == b"ready\n"
        start = await procscan.process_start(process.pid)
        assert start is not None
        os.kill(process.pid, signal.SIGSTOP)
        await until(lambda: state(process.pid) == "T")
        os.kill(process.pid, signal.SIGHUP)
        assert state(process.pid) == "T"
        sent = signals_sent(monkeypatch)
        scan = await scan_of(monkeypatch, replace(CLI, pid=process.pid, start=start))
        await harness.hub.hang_up_abandoned(scan)
        assert await promptly(process.wait()) == 3
        assert sent == [(process.pid, signal.SIGCONT)]
    finally:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        harness.close()
