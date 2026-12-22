"""Terminals no scan used to see, because nothing led one to their session.

A session an app launched is never mirrored, so with no process of the device's in it, after a
restart or thirty idle minutes, only a CLI that names it leads there. One the device took over is
not held (A58), so its process did not count as the device's own, and never made way for a terminal
that came back.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude import holders as claude_holders
from rc_client.agents.claude import transcripts
from rc_client.agents.claude.holders import Holder, HolderScan
from rc_client.agents.codex import rollouts
from rc_client.agents.grok import sessions as grok_sessions
from rc_client.errors import RcError
from rc_client.models import AgentInfo, Session
from rc_client.registry import Registry
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions.hub import SessionEntry, SessionHub
from rc_client.sessions.mirror import MirrorService
from tests.test_hub import FakeRunner
from tests.test_session_start import FakeAttachment

SESSION = "launched"
CLI = 900


class Device:
    """A device that has restarted, with one session in its registry that an app launched."""

    def __init__(self, directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.directory = str(directory)
        self.clis: list[Holder] = []
        self.told: list[tuple[str, str]] = []
        self.registry = Registry(directory / "state.sqlite3")
        self.registry.upsert_session(
            Session(SESSION, "dev-1", "claude", self.directory, "t", origin="remote", held=True)
        )
        info = AgentInfo("claude", available=True, capabilities=["takeover"])
        self.hub = SessionHub(self.registry, self._publish, "dev-1", lambda: [info])
        self.hub.load()
        self.mirror = MirrorService(self.hub)

        monkeypatch.setattr(mirror_module, "scan_holders", self.look)
        for module in (transcripts, rollouts, grok_sessions):
            monkeypatch.setattr(module, "discover", lambda *args: [])

    async def look(self, *args: Any, **options: Any) -> HolderScan:
        return HolderScan(holders=list(self.clis), complete=True)

    async def _publish(self, frame: dict[str, Any]) -> None:
        if frame.get("type") == "session.updated":
            self.told.append((frame["session"]["control"], frame["session"]["state"]))

    @property
    def entry(self) -> SessionEntry:
        return self.hub.entry(SESSION)

    def row(self) -> tuple[str, str]:
        return self.entry.session.control, self.entry.session.state

    def runs_a_cli(self, session_id: str | None) -> None:
        self.clis = [Holder(CLI, (CLI, "t0"), session_id=session_id, cwd=self.directory)]

    async def scan(self) -> None:
        await self.mirror.scan_once(settings=False)


@pytest.fixture
async def device(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Device]:
    made = Device(tmp_path, monkeypatch)
    yield made
    await made.hub.close()
    made.registry.close()


async def test_a_scan_finds_the_cli_that_names_the_session(device: Device) -> None:
    device.runs_a_cli(SESSION)
    await device.scan()
    assert device.told[-1] == device.row() == ("terminal", "readonly")
    assert device.entry.holder_pid == CLI

    device.clis = []
    await device.scan()
    assert device.told[-1] == device.row() == ("remote", "idle")


async def test_a_cli_that_only_shares_its_directory_is_not_in_it(device: Device) -> None:
    device.runs_a_cli(None)
    await device.scan()
    assert device.row() == ("remote", "idle")


async def test_a_scan_that_finds_nobody_leaves_its_state_alone(device: Device) -> None:
    device.entry.session.state = "error"
    await device.scan()
    assert device.row() == ("remote", "error")
    assert device.told == []


async def test_a_take_over_whose_own_process_does_not_start_says_the_terminal_is_gone(
    device: Device, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def ends_the_cli(*args: Any) -> bool:
        return True

    async def does_not_start(*args: Any, **options: Any) -> None:
        raise RcError("agent_unavailable", "claude does not start")

    monkeypatch.setattr(claude_holders, "release_holder", ends_the_cli)
    monkeypatch.setattr(device.hub, "_build_runner", does_not_start)
    device.entry.holder_pid, device.entry.holder_identity = CLI, (CLI, "t0")
    await device.hub.terminal_holds(device.entry, True)

    with pytest.raises(RcError, match="does not start"):
        await device.hub.takeover({"session_id": SESSION})

    assert device.told[-1] == device.row() == ("remote", "idle")


@pytest.mark.parametrize("message", [False, True])
@pytest.mark.parametrize("comes_back", ["terminal", "shared"])
async def test_a_terminal_that_comes_back_to_a_session_the_device_took_over_has_it_alone(
    device: Device, monkeypatch: pytest.MonkeyPatch, comes_back: str, message: bool
) -> None:
    """A CLI the shim did not start is found by a scan; the bridge of one it started dials in."""

    async def start_of(pid: int) -> str:
        return "t0"

    async def ends_the_cli(*args: Any) -> bool:
        device.clis = []
        return True

    async def build_runner(entry: SessionEntry, *args: Any, **options: Any) -> FakeRunner:
        return FakeRunner(entry.channel)

    monkeypatch.setattr(claude_holders, "release_holder", ends_the_cli)
    monkeypatch.setattr(claude_holders, "scan_holders", device.look)
    monkeypatch.setattr(device.hub, "_build_runner", build_runner)
    monkeypatch.setattr(device.hub, "process_start", start_of)
    device.entry.session.held = False
    device.entry.holder_pid, device.entry.holder_identity = CLI, (CLI, "t0")
    await device.hub.terminal_holds(device.entry, True)
    await device.hub.takeover({"session_id": SESSION})
    runner = device.entry.runner
    assert isinstance(runner, FakeRunner)
    if message:
        await device.hub.send({"session_id": SESSION, "id": "one", "text": "go on"})
        await runner.finish()

    if comes_back == "shared":
        await device.hub.attach_registered(FakeAttachment(SESSION, pid=CLI))
    else:
        device.runs_a_cli(SESSION)
        await device.scan()

    assert device.told[-1][0] == device.row()[0] == comes_back
    assert device.entry.runner is None
    assert runner.closed
