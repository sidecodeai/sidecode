"""The loops the device keeps itself current with go on, whatever becomes of one of their rounds.

Two of them once ended without a word, and for days nothing noticed that a terminal had closed.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable, Coroutine, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from rc_client import daemon as daemon_module
from rc_client import procscan, rounds
from rc_client.agents.antigravity import service as agy_module
from rc_client.agents.antigravity.service import AntigravityService
from rc_client.agents.claude import transcripts
from rc_client.agents.claude.holders import HolderScan
from rc_client.agents.claude.transcripts import TranscriptInfo
from rc_client.agents.codex import rollouts
from rc_client.agents.grok import sessions as grok_sessions
from rc_client.config import Config
from rc_client.daemon import Daemon
from rc_client.registry import Registry
from rc_client.rounds import run_round
from rc_client.sessions import idle as idle_module
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions import resume as resume_module
from rc_client.sessions.hub import SessionHub
from rc_client.sessions.idle import IdleRelease
from rc_client.sessions.mirror import MirrorService
from rc_client.sessions.resume import ResumeScheduler
from tests.process_helpers import promptly, until

GIVEN_UP = "a round took too long and was given up"
WAITED_FOR = "a round is taking too long and is still waited for"


class Round:
    """What a loop runs each time in a test: `first` the first time, and then nothing at all."""

    def __init__(self, first: Callable[[], Awaitable[None]]) -> None:
        self._first = first
        self.count = 0

    async def __call__(self, *args: Any, **options: Any) -> list[Any]:
        self.count += 1
        if self.count == 1:
            await self._first()
        return []


@dataclass(frozen=True)
class Bench:
    """What the loops need around them."""

    hub: SessionHub
    monkeypatch: pytest.MonkeyPatch


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Bench]:
    registry = Registry(tmp_path / "state.sqlite3")

    async def publish(frame: dict[str, Any]) -> None:
        return None

    for module, name in (
        (mirror_module, "SCAN_INTERVAL"),
        (mirror_module, "TAIL_INTERVAL"),
        (daemon_module, "AGENT_REFRESH_INTERVAL"),
        (idle_module, "CHECK_EVERY"),
        (resume_module, "CHECK_INTERVAL"),
    ):
        monkeypatch.setattr(module, name, 0.01)
    yield Bench(SessionHub(registry, publish, "dev-1", lambda: []), monkeypatch)
    registry.close()


Loop = Callable[[Bench, Round], Coroutine[Any, Any, None]]


def first_scan(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    mirror = MirrorService(bench.hub)
    bench.monkeypatch.setattr(mirror, "scan_once", step)
    return mirror._scan_loop()


def settings_backfill(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    """It goes on until a round says it is through, which none of these does."""
    mirror = MirrorService(bench.hub)
    mirror._settled.set()
    bench.monkeypatch.setattr(mirror, "_backfill_known", step)
    return mirror._settings_loop()


def later_scan(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    mirror = MirrorService(bench.hub)

    async def scan(*, settings: bool = True, **options: Any) -> None:
        # The first one reads no settings.
        if settings:
            await step()

    bench.monkeypatch.setattr(mirror, "scan_once", scan)
    return mirror._scan_loop()


def agent_tick(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    return MirrorService(bench.hub)._tick_loop("codex", step, lambda: None)  # type: ignore[arg-type]


def terminal_tail(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    mirror = MirrorService(bench.hub)
    bench.monkeypatch.setattr(mirror, "tail_once", step)
    return mirror._tail_loop()


def agy_check(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    return AntigravityService()._every(0.01, step)  # type: ignore[arg-type]


def agent_refresh(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    config = Config(
        gateway_origin="http://127.0.0.1:8787", device_id="dev-1", device_token="t", name="test"
    )
    daemon = Daemon(config)
    daemon.agents = []
    bench.monkeypatch.setattr(daemon_module, "detect_all", step)

    async def refresh() -> None:
        try:
            await daemon._refresh_loop()
        finally:
            daemon.registry.close()

    return refresh()


def idle_release(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    idle = IdleRelease(bench.hub)
    bench.monkeypatch.setattr(idle, "sweep", step)
    return idle._loop()


def resume_scheduler(bench: Bench, step: Round) -> Coroutine[Any, Any, None]:
    scheduler = ResumeScheduler(bench.hub)
    bench.monkeypatch.setattr(scheduler, "tick", step)
    return scheduler._loop()


# The loops whose rounds are given up after a while, and the ones that would lose something by it.
LIMITED: list[Loop] = [
    first_scan,
    settings_backfill,
    later_scan,
    agent_tick,
    agy_check,
    agent_refresh,
]
UNLIMITED: list[Loop] = [terminal_tail, idle_release, resume_scheduler]


async def goes_on(loop: Coroutine[Any, Any, None], step: Round) -> bool:
    """Whether the loop runs another round after the first, and is still running then."""
    task = asyncio.create_task(loop)
    try:
        await until(lambda: step.count > 2 or task.done())
        return not task.done()
    finally:
        task.cancel()
        await asyncio.wait({task})


@pytest.mark.parametrize("loop", LIMITED + UNLIMITED)
async def test_a_round_that_fails_is_followed_by_the_next(bench: Bench, loop: Loop) -> None:
    async def fails() -> None:
        raise OSError("the state directory is unreadable")

    step = Round(fails)

    assert await goes_on(loop(bench, step), step)


@pytest.mark.parametrize("loop", LIMITED + UNLIMITED)
async def test_a_round_cancelled_from_inside_is_followed_by_the_next(
    bench: Bench, loop: Loop
) -> None:
    """Closing an agent's connection cancels whatever is still waiting for an answer on it."""

    async def waits_on_a_closed_connection() -> None:
        answer: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        answer.cancel()
        await answer

    step = Round(waits_on_a_closed_connection)

    assert await goes_on(loop(bench, step), step)


@pytest.mark.parametrize("loop", LIMITED)
async def test_a_round_that_never_ends_is_given_up_and_followed_by_the_next(
    bench: Bench, loop: Loop, caplog: pytest.LogCaptureFixture
) -> None:
    for module in (mirror_module, agy_module, daemon_module):
        bench.monkeypatch.setattr(module, "ROUND_LIMIT", 0.05, raising=False)

    async def never_ends() -> None:
        await asyncio.Event().wait()

    step = Round(never_ends)

    assert await goes_on(loop(bench, step), step)
    assert [record.message for record in caplog.records].count(GIVEN_UP) == 1


@pytest.mark.parametrize("loop", UNLIMITED)
async def test_a_round_that_would_lose_something_is_waited_for_however_long_it_takes(
    bench: Bench, loop: Loop, caplog: pytest.LogCaptureFixture
) -> None:
    bench.monkeypatch.setattr(rounds, "ROUND_LIMIT", 0.05)
    ended: list[bool] = []

    def said() -> list[str]:
        return [record.message for record in caplog.records]

    async def takes_long() -> None:
        await until(lambda: WAITED_FOR in said())
        await asyncio.sleep(0.15)
        ended.append(True)

    step = Round(takes_long)

    assert await goes_on(loop(bench, step), step)
    assert ended == [True]
    assert said() == [WAITED_FOR]


@pytest.mark.parametrize("loop", LIMITED + UNLIMITED)
async def test_stopping_a_loop_ends_the_round_it_is_in(bench: Bench, loop: Loop) -> None:
    ended: list[bool] = []

    async def never_ends() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            ended.append(True)

    step = Round(never_ends)
    task = asyncio.create_task(loop(bench, step))
    await until(lambda: step.count == 1)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await promptly(task)
    assert ended == [True]
    assert step.count == 1


# ------------------------------------------------ the threads the rounds read in


@dataclass(frozen=True)
class Read:
    """One of the reads a scan makes in a thread: its name, and a round that comes to it."""

    module: ModuleType
    name: str
    step: Callable[[MirrorService], Awaitable[Any]]


READS = {
    "claude transcripts": Read(transcripts, "discover", MirrorService.scan_once),
    "codex rollouts": Read(rollouts, "discover", MirrorService.scan_once),
    "grok logs": Read(grok_sessions, "discover", MirrorService.scan_once),
    "adopted settings": Read(transcripts, "latest_settings", MirrorService.scan_once),
    "known settings": Read(transcripts, "latest_settings", MirrorService._backfill_known),
    "process table": Read(procscan, "_linux_scan", lambda _: procscan.scan_processes()),
    "open files": Read(procscan, "_linux_written_paths", lambda _: procscan._written_paths([1])),
}


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
async def test_a_read_that_never_returns_leaves_the_shared_threads_to_everything_else(
    bench: Bench, read: Read
) -> None:
    """Giving a round up does not end the read it was in, which goes on in its thread."""
    over = threading.Event()
    reading: list[int] = []

    def never_returns(*args: Any) -> None:
        reading.append(threading.get_ident())
        over.wait()

    async def no_terminal() -> HolderScan:
        return HolderScan(holders=[], complete=True)

    for module in (transcripts, rollouts, grok_sessions):
        bench.monkeypatch.setattr(module, "discover", lambda *args: [])
    bench.monkeypatch.setattr(mirror_module, "scan_holders", no_terminal)
    bench.monkeypatch.setattr(procscan, "IS_LINUX", True)
    bench.monkeypatch.setattr(read.module, read.name, never_returns)
    bench.monkeypatch.setattr(rounds, "_THREADS", {})
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(2))
    mirror = MirrorService(bench.hub)
    live = TranscriptInfo("live", path="/nonexistent/live.jsonl", cwd="/repo", size=0, mtime=0.0)
    mirror._adopt_claude([live])

    async def give_a_round_up() -> None:
        await run_round(
            lambda: read.step(mirror), mirror_module.log, "the round failed", limit=0.05
        )

    async def until_it_hangs() -> None:
        while not reading:
            await give_a_round_up()

    try:
        await promptly(until_it_hangs())
        for _ in range(3):
            await give_a_round_up()

        assert len(reading) == 1, "one thread, however many rounds were given up in it"
        assert await promptly(asyncio.to_thread(lambda: "an answer")) == "an answer"
    finally:
        over.set()
