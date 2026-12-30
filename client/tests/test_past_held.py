"""A81: an older session that a terminal still has open is the terminal's."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import pytest

from rc_client.agents.base import SessionRunner
from rc_client.agents.claude import holders
from rc_client.agents.codex import holding as codex_holding
from rc_client.agents.codex import runtime as codex_runtime
from rc_client.agents.grok import holding as grok_holding
from rc_client.agents.grok import runtime as grok_runtime
from rc_client.config import MirrorConfig
from rc_client.errors import RcError
from rc_client.models import Session, now_ms
from rc_client.procscan import Proc, Writers
from rc_client.sessions import hub as hub_module
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions.mirror import MirrorService
from tests import test_past_codex, test_past_grok
from tests.past_helpers import JUNE, Device, transcript, user, written
from tests.process_helpers import promptly
from tests.test_past_sessions import scan

TUI = Proc(pid=4711, ppid=1, command="codex", start="Mon Jun  1 00:00:00 2026")
# What a Grok TUI that crashed leaves in the registry: no process has such a number.
DEAD = {"session_id": "g1", "pid": 2**22 + 1, "cwd": "/work/app"}


class Terminals:
    """Which files the TUIs write, as every look at the processes finds it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.files: list[Path] = []
        self.procs: tuple[Proc, ...] = (TUI,)
        self.complete = True
        self.looks = 0
        # What happens while a look goes on.
        self.meanwhile: Callable[[], Awaitable[Any]] | None = None
        for module in (codex_holding, grok_holding, mirror_module):
            monkeypatch.setattr(module, "file_writers", self._writers)

    async def _writers(self, names: frozenset[str]) -> Writers:
        self.looks += 1
        by_path: dict[str, tuple[Proc, ...]] = {}
        if self.complete:
            by_path = {os.path.realpath(path): self.procs for path in self.files}
        if self.meanwhile is not None:
            await self.meanwhile()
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
    stored = next(each for each in device.registry.load_sessions() if each.session_id == "t1")
    assert not stored.held, "nor does it after a restart"
    terminals.files = []
    await scan(mirror_of(device))
    assert session.control == "none"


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
    assert not device.hub.entry("t1").session.held


@pytest.mark.parametrize("agent", ["codex", "claude"])
async def test_a_look_that_never_ends_lets_the_session_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminals: Terminals, agent: str
) -> None:
    async def never(*args: Any, **kwargs: Any) -> Any:
        await asyncio.Event().wait()

    monkeypatch.setattr(hub_module, "LOOK_LIMIT", 0.05)
    terminals.meanwhile = never
    rollout()
    transcript("s1", [user("Hello", JUNE)], at=JUNE)
    device = Device(tmp_path)
    runs = Runs(device, monkeypatch)
    session_id = {"codex": "t1", "claude": "s1"}[agent]
    assert (await promptly(device.open(session_id, agent)))["control"] == "none"
    monkeypatch.setattr(holders, "scan_holders", never)
    assert (await promptly(refused(device, session_id))).code == "timeout"
    assert runs.started == 0
    assert not device.hub.entry(session_id).lock.locked()


async def test_an_opening_does_not_take_a_session_from_the_device_s_own_process(
    tmp_path: Path, terminals: Terminals
) -> None:
    """The look began while a terminal was there, and a message has started a process since."""
    terminals.files = [rollout()]
    device = Device(tmp_path)
    device.hub.register_mirrored(Session("t1", "d1", "codex", "/work/app", origin="terminal"))
    entry = device.hub.entry("t1")

    async def starts() -> None:
        entry.runner, entry.session.control = cast("SessionRunner", object()), "remote"

    terminals.meanwhile = starts
    await device.hub.look_for_terminal(entry)
    assert (entry.session.control, entry.holder_pid) == ("remote", None)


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


@pytest.mark.parametrize("left", [(), (DEAD,)], ids=["gone", "its row left behind"])
@pytest.mark.parametrize(
    ("row", "control"),
    [
        ({"session_id": "g1", "pid": os.getpid(), "cwd": "/work/app"}, "terminal"),
        ("g1", "terminal"),
        (DEAD, "none"),
        ({"session_id": "g2", "pid": os.getpid(), "cwd": "/work/app"}, "none"),
    ],
)
async def test_grok_s_registry_says_whether_a_tui_is_in_an_older_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    terminals: Terminals,
    row: Any,
    control: str,
    left: Any,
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
        registry_of_grok(*left)
        await scan(mirror)
        assert device.hub.entry("g1").session.control == "none"


@pytest.mark.parametrize("rows", [None, (), (DEAD,), ("g2",)])
async def test_the_writers_of_grok_s_log_are_asked_when_its_registry_has_nobody(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminals: Terminals, rows: Any
) -> None:
    """Not every TUI is in the registry, which can be left over from another one."""
    test_past_grok.session("g1", test_past_grok.HELLO, generated_title="A greeting")
    if rows is not None:
        registry_of_grok(*rows)
    device = Device(tmp_path)
    runs = Runs(device, monkeypatch)
    assert (await device.open("g1", "grok"))["control"] == "none"
    terminals.files = [test_past_grok.folder("g1") / "updates.jsonl"]
    assert (await device.open("g1", "grok"))["control"] == "terminal"
    device.hub.entry("g1").session.control = "none"
    assert (await refused(device, "g1")).code == "conflict"
    assert runs.started == 0


async def test_the_file_is_found_for_a_session_whose_file_the_device_does_not_know(
    terminals: Terminals,
) -> None:
    terminals.files = [rollout()]
    found = await codex_holding.terminal_holding("t1", None)
    assert (found.held, found.path, found.proc) == (True, str(terminals.files[0]), TUI)
    assert (await codex_holding.terminal_holding("t2", None)).held is False
