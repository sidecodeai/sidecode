"""A81: an older session that a terminal still has open is the terminal's."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.codex import holding as codex_holding
from rc_client.agents.codex import runtime as codex_runtime
from rc_client.agents.grok import holding as grok_holding
from rc_client.agents.grok import runtime as grok_runtime
from rc_client.config import MirrorConfig
from rc_client.errors import RcError
from rc_client.models import Session, now_ms
from rc_client.procscan import Proc, Writers
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions.mirror import MirrorService
from tests import test_past_codex, test_past_grok
from tests.past_helpers import JUNE, Device, written
from tests.test_past_sessions import scan

TUI = Proc(pid=4711, ppid=1, command="codex", start="Mon Jun  1 00:00:00 2026")


class Terminals:
    """Which files the TUIs write, as every look at the processes finds it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.files: list[Path] = []
        self.complete = True
        for module in (codex_holding, grok_holding, mirror_module):
            monkeypatch.setattr(module, "file_writers", self._writers)

    async def _writers(self, names: frozenset[str]) -> Writers:
        by_path: dict[str, tuple[Proc, ...]] = {}
        if self.complete:
            by_path = {os.path.realpath(path): (TUI,) for path in self.files}
        return Writers(by_path, self.complete)


class Runs:
    """The device's own agent process, which only counts that it was to be started."""

    def __init__(self, device: Device, monkeypatch: pytest.MonkeyPatch) -> None:
        self.started = 0
        monkeypatch.setattr(device.hub, "_build_runner", self._build)

    async def _build(self, *args: Any, **kwargs: Any) -> Runs:
        return self

    async def start(self) -> None:
        self.started += 1
        raise RcError("agent_unavailable", "started")


@pytest.fixture
def terminals(monkeypatch: pytest.MonkeyPatch) -> Terminals:
    return Terminals(monkeypatch)


def mirror_of(device: Device) -> MirrorService:
    return MirrorService(device.hub, MirrorConfig(max_sessions=5, max_age_days=14))


def rollout(at: int = JUNE) -> Path:
    return test_past_codex.rollout(codex_runtime.CODEX_HOME, "t1", "Run the tests", at)


def registry_of_grok(*rows: Any) -> None:
    grok_runtime.active_sessions_file().parent.mkdir(parents=True, exist_ok=True)
    grok_runtime.active_sessions_file().write_text(json.dumps(rows), encoding="utf-8")


async def refused(device: Device, session_id: str, method: str = "send") -> RcError:
    params = {"session_id": session_id, "id": "r1", "text": "Go on", "name": "compact"}
    with pytest.raises(RcError) as caught:
        await getattr(device.hub, method)(params)
    return caught.value


async def test_an_opened_thread_a_tui_has_open_is_the_terminal_s_until_it_lets_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminals: Terminals
) -> None:
    terminals.files = [rollout()]
    device = Device(tmp_path)
    runs = Runs(device, monkeypatch)
    opened = await device.open("t1", "codex")
    assert (opened["control"], opened["state"]) == ("terminal", "readonly")
    assert opened["updated_at"] == JUNE, "being looked at is nothing that happened in it"
    assert device.hub.entry("t1").holder_pid == TUI.pid, "which Close needs"
    assert (await refused(device, "t1")).code == "conflict"

    mirror = mirror_of(device)
    await scan(mirror)
    assert "t1" in mirror._codex
    more = test_past_codex.spoken("u2", "UserMessage", "text", "Again", now_ms())
    written(terminals.files[0], [more], JUNE)
    await scan(mirror)
    said = [event["text"] for event in await device.history("t1")]
    assert said == ["Run the tests", "Ok.", "Again"], "what it says there is read"

    terminals.files = []
    await scan(mirror)
    assert device.hub.entry("t1").session.control == "none"
    await scan(mirror)
    assert "t1" not in mirror._codex, "nobody has it, so its file is not followed any more"
    assert runs.started == 0
    assert (await refused(device, "t1")).message.endswith("started")
    assert runs.started == 1


@pytest.mark.parametrize("method", ["send", "command"])
async def test_a_tui_that_came_after_the_opening_is_found_before_a_second_process_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminals: Terminals, method: str
) -> None:
    path = rollout()
    device = Device(tmp_path)
    device.agents[1].capabilities.append("commands")
    runs = Runs(device, monkeypatch)
    assert (await device.open("t1", "codex"))["control"] == "none"
    terminals.files = [path]
    assert (await refused(device, "t1", method)).code == "conflict"
    assert runs.started == 0
    session = device.hub.entry("t1").session
    assert (session.control, session.state) == ("terminal", "readonly")
    assert not session.held, "a message that was refused does not make it the device's"


async def test_a_look_that_cannot_be_finished_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminals: Terminals
) -> None:
    rollout()
    terminals.complete = False
    device = Device(tmp_path)
    runs = Runs(device, monkeypatch)
    assert (await device.open("t1", "codex"))["control"] == "none"
    assert (await refused(device, "t1")).code == "timeout"
    assert runs.started == 0


async def test_a_session_an_app_started_is_asked_about_each_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminals: Terminals
) -> None:
    """The mirror does not follow one, so nothing would say that the terminal has let go."""
    terminals.files = [rollout()]
    device = Device(tmp_path)
    runs = Runs(device, monkeypatch)
    session = Session("t1", "d1", "codex", "/work/app", origin="remote", control="remote")
    device.hub.register_mirrored(session)
    assert (await refused(device, "t1")).code == "conflict"
    assert (runs.started, session.control) == (0, "remote")
    terminals.files = []
    assert (await refused(device, "t1")).message.endswith("started")


@pytest.mark.parametrize(
    ("row", "control"),
    [
        ({"session_id": "g1", "pid": os.getpid(), "cwd": "/work/app"}, "terminal"),
        ("g1", "terminal"),
        ({"session_id": "g1", "pid": 2**22 + 1, "cwd": "/work/app"}, "none"),
        ({"session_id": "g2", "pid": os.getpid(), "cwd": "/work/app"}, "none"),
    ],
)
async def test_grok_s_registry_says_whether_a_tui_is_in_an_older_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminals: Terminals, row: Any, control: str
) -> None:
    test_past_grok.session("g1", test_past_grok.HELLO, generated_title="A greeting")
    registry_of_grok(row)
    device = Device(tmp_path)
    runs = Runs(device, monkeypatch)
    opened = await device.open("g1", "grok")
    assert opened["control"] == control
    refusal = await refused(device, "g1")
    assert refusal.code == ("conflict" if control == "terminal" else "agent_unavailable")
    assert runs.started == (control == "none")
    if control == "terminal":
        mirror = mirror_of(device)
        await scan(mirror)
        assert "g1" in mirror._grok
        registry_of_grok()
        await scan(mirror)
        assert device.hub.entry("g1").session.control == "none"


async def test_without_a_registry_the_writers_of_grok_s_log_are_asked(
    tmp_path: Path, terminals: Terminals
) -> None:
    test_past_grok.session("g1", test_past_grok.HELLO, generated_title="A greeting")
    terminals.files = [test_past_grok.folder("g1") / "updates.jsonl"]
    assert (await Device(tmp_path).open("g1", "grok"))["control"] == "terminal"


async def test_the_file_is_found_for_a_session_whose_file_the_device_does_not_know(
    terminals: Terminals,
) -> None:
    terminals.files = [rollout()]
    found = await codex_holding.terminal_holding("t1", None)
    assert (found.held, found.path, found.proc) == (True, str(terminals.files[0]), TUI)
    assert (await codex_holding.terminal_holding("t2", None)).held is False
