"""A scan looks at the processes first, and says what it saw a moment later.

A close that had ended a session's CLI in between used to be undone by it: the session came back
from the Archive, in a terminal that was gone. So was a take over, and for good.
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from collections.abc import AsyncIterator, Callable, Coroutine
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from rc_client.agents import registry as agents
from rc_client.agents.claude import holders as claude_holders
from rc_client.agents.claude import transcripts
from rc_client.agents.claude.holders import Holder, HolderScan
from rc_client.agents.claude.transcripts import TranscriptInfo
from rc_client.agents.codex import rollouts
from rc_client.agents.codex.rollouts import RolloutInfo
from rc_client.agents.grok import sessions as grok_sessions
from rc_client.agents.grok.sessions import GrokSessionInfo
from rc_client.models import AgentInfo
from rc_client.procscan import Proc, Writers
from rc_client.registry import Registry
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions.hub import SessionEntry, SessionHub
from rc_client.sessions.mirror import MirrorService
from tests.process_helpers import SOON, promptly, until
from tests.test_hub import FakeRunner
from tests.test_session_start import FakeAttachment

SESSION = "live"
CLI = Proc(900, 1, "t0", "the agent's CLI")


class Look:
    """Whether the CLI runs, as each look at the processes sees it; the test may hold one back."""

    def __init__(self) -> None:
        self.cli_runs = True
        self.begun, self.may_answer = threading.Event(), threading.Event()
        self.may_answer.set()

    def __call__(self) -> bool:
        seen = self.cli_runs
        self.begun.set()
        self.may_answer.wait(SOON)
        return seen


def finds(*found: Any) -> Callable[..., list[Any]]:
    return lambda *args: list(found)


class Device:
    """A device that mirrors one session of one agent, which a terminal holds."""

    def __init__(self, agent: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.look = Look()
        self.registry = Registry(tmp_path / "state.sqlite3")
        info = AgentInfo(agent, available=True, capabilities=["close_terminal", "takeover"])

        async def publish(frame: dict[str, Any]) -> None:
            return None

        self.hub = SessionHub(self.registry, publish, "dev-1", lambda: [info])
        self.mirror = MirrorService(self.hub)
        self._discover(agent, tmp_path, monkeypatch)
        self._look_through(tmp_path, monkeypatch)

        async def ends_the_cli(*args: Any) -> bool:
            self.look.cli_runs = False
            return True

        monkeypatch.setattr(agents, "close_terminal_in_agent", ends_the_cli)
        monkeypatch.setattr(claude_holders, "release_holder", ends_the_cli)

    @staticmethod
    def _discover(agent: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        path, cwd, now = str(tmp_path / "live.jsonl"), str(tmp_path), time.time()
        sessions: dict[str, tuple[ModuleType, Any]] = {
            "claude": (transcripts, TranscriptInfo(SESSION, path, cwd, size=0, mtime=now)),
            "codex": (rollouts, RolloutInfo(SESSION, path, cwd, size=0, mtime=now)),
            "grok": (grok_sessions, GrokSessionInfo(SESSION, path, cwd, mtime=now)),
        }
        for name, (module, session) in sessions.items():
            monkeypatch.setattr(module, "discover", finds(session) if name == agent else finds())

    def _look_through(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Every way the mirror has to see the CLI goes through the one look."""
        log = os.path.realpath(tmp_path / "live.jsonl")

        async def holders() -> HolderScan:
            cli = Holder(pid=CLI.pid, identity=CLI.identity, session_id=SESSION, cwd=str(tmp_path))
            seen = await asyncio.to_thread(self.look)
            return HolderScan(holders=[cli] if seen else [], complete=True)

        async def writers(names: frozenset[str]) -> Writers:
            seen = await asyncio.to_thread(self.look)
            return Writers(by_path={log: (CLI,)} if seen else {}, complete=True)

        def registered() -> tuple[set[str], bool]:
            return {SESSION} if self.look() else set(), True

        monkeypatch.setattr(mirror_module, "scan_holders", holders)
        monkeypatch.setattr(mirror_module, "file_writers", writers)
        monkeypatch.setattr(grok_sessions, "active_ids", registered)

    @property
    def entry(self) -> SessionEntry:
        return self.hub.entry(SESSION)

    def row(self) -> tuple[str, str, bool]:
        session = self.entry.session
        return session.control, session.state, session.archived

    def works(self) -> None:
        """A turn runs in the terminal, as far as the file of the session says."""
        for claude in self.mirror._claude.values():
            claude.tailer.awaiting_reply = True
        for codex in self.mirror._codex.values():
            codex.tailer.running = True
        for grok in self.mirror._grok.values():
            grok.tailer.running = True

    async def scan(self) -> None:
        await promptly(self.mirror.scan_once(settings=False))

    async def scan_overtaken_by(self, request: Coroutine[Any, Any, Any]) -> None:
        """A scan that sees the CLI, and says so only when the request has been carried out."""
        self.look.begun.clear()
        self.look.may_answer.clear()
        scan = asyncio.create_task(self.scan())
        await until(self.look.begun.is_set)
        try:
            await promptly(request)
        finally:
            self.look.may_answer.set()
        await scan


@pytest.fixture(params=["claude", "codex", "grok", "grok without a registry"])
async def device(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Device]:
    agent, _, registry_is_off = request.param.partition(" ")
    made = Device(agent, tmp_path, monkeypatch)
    if registry_is_off:
        monkeypatch.setattr(grok_sessions, "active_ids", lambda: (set(), False))
    yield made
    await made.hub.close()
    made.registry.close()


@pytest.mark.parametrize("working", [True, False])
async def test_a_scan_that_had_seen_the_cli_does_not_bring_a_closed_session_back(
    device: Device, working: bool
) -> None:
    await device.scan()
    if working:
        device.works()
    await device.scan()
    assert device.row() == ("terminal", "running" if working else "readonly", False)

    await device.scan_overtaken_by(device.hub.archive({"session_id": SESSION, "archived": True}))

    assert device.row() == ("none", "stopped", True)
    assert device.entry.holder_pid is None
    await device.scan()
    assert device.row() == ("none", "stopped", True)


@pytest.mark.parametrize("device", ["claude"], indirect=True)
async def test_nor_one_that_a_terminal_took_after_the_scan_had_begun(device: Device) -> None:
    """Nobody held it as the scan began, and nobody holds it after the close. Its turn was cut off
    in an earlier terminal, so what the scan had seen took it out of the Archive for good."""
    device.look.cli_runs = False
    await device.scan()
    device.works()
    device.look.cli_runs = True

    async def reopened_and_closed() -> None:
        await device.hub.attach_registered(FakeAttachment(SESSION, pid=CLI.pid))
        assert device.row()[0] == "shared"
        await device.hub.archive({"session_id": SESSION, "archived": True})

    await device.scan_overtaken_by(reopened_and_closed())

    assert device.row() == ("none", "stopped", True)


@pytest.mark.parametrize("device", ["claude"], indirect=True)
async def test_a_scan_that_had_seen_the_cli_does_not_give_back_a_session_that_was_taken_over(
    device: Device, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It would stay the terminal's: no later scan asks who holds a session the device runs."""

    async def build_runner(entry: SessionEntry, *args: Any, **options: Any) -> FakeRunner:
        return FakeRunner(entry.channel)

    monkeypatch.setattr(device.hub, "_build_runner", build_runner)
    await device.scan()
    assert device.row() == ("terminal", "readonly", False)

    await device.scan_overtaken_by(device.hub.takeover({"session_id": SESSION}))

    assert device.row() == ("remote", "idle", False)
    await device.scan()
    assert device.row() == ("remote", "idle", False)
