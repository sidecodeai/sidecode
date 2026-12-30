"""A81: a TUI with an app-server of its own is in a thread that the shared daemon only lists."""

from __future__ import annotations

from typing import Any

import pytest

from rc_client.agents.codex import runtime
from rc_client.agents.codex.daemon.session import CodexDaemonSession
from rc_client.agents.codex.holding import in_terminals
from rc_client.config import MirrorConfig
from rc_client.errors import RcError
from rc_client.models import now_ms
from rc_client.procscan import Proc
from rc_client.sessions.mirror import MirrorService
from rc_client.sessions.past import PastSessions
from tests.past_helpers import JUNE, infos, written
from tests.test_codex_daemon_sessions import THREAD, Harness, harness, started
from tests.test_past_codex import rollout, spoken
from tests.test_past_held import TUI, Terminals

__all__ = ["harness"]

DAEMON = Proc(99, 1, "Mon Jun  1 00:00:00 2026", "/opt/codex app-server --listen unix://", False)


class Beside:
    """A device whose daemon is there, and the rollout of one of the daemon's threads."""

    def __init__(self, harness: Harness, terminals: Terminals) -> None:
        self.harness, self.terminals, self.hub = harness, terminals, harness.hub
        self.path = rollout(runtime.CODEX_HOME, THREAD, "Run the tests", JUNE)
        self.hub._agents = lambda: infos(path="/bin/codex")
        harness.terminals.cwds.clear()
        self.mirror = MirrorService(
            self.hub, MirrorConfig(max_sessions=5, max_age_days=14), codex_daemon=harness.service
        )

    @property
    def control(self) -> str:
        return self.hub.entry(THREAD).session.control

    def written_by(self, *procs: Proc) -> None:
        self.terminals.files, self.terminals.procs = [self.path] if procs else [], procs

    async def opened(self) -> tuple[str, str]:
        asked = {"device_id": "dev-1", "agent": "codex", "session_id": THREAD}
        session = (await PastSessions(self.hub).open(asked))["session"]
        return session["control"], session["state"]

    async def send(self) -> dict[str, Any]:
        return await self.hub.send({"session_id": THREAD, "text": "Go on", "mode": "auto"})

    async def refusal(self) -> str:
        with pytest.raises(RcError) as refused:
            await self.send()
        return refused.value.code

    async def scans(self) -> None:
        """What both of those that say who has a thread do every ten seconds."""
        await self.harness.service.refresh()
        await self.mirror.scan_once()
        await self.mirror.tail_once()

    @property
    def resumed(self) -> int:
        return len(self.harness.daemon.sent("thread/resume"))


@pytest.fixture
async def beside(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> Beside:
    await started(harness, loaded=[])
    harness.daemon.replies["thread/read"] = harness.daemon.replies["thread/resume"]
    return Beside(harness, Terminals(monkeypatch))


@pytest.mark.parametrize("listed", [True, False], ids=["in the index", "too old for the index"])
async def test_a_thread_a_tui_has_in_an_app_server_of_its_own(beside: Beside, listed: bool) -> None:
    if not listed:
        beside.harness.service._forget(THREAD)
        beside.harness.daemon.replies["thread/list"] = {"data": []}
    beside.written_by(TUI, DAEMON)
    assert await beside.opened() == ("terminal", "readonly")
    assert await beside.refusal() == "conflict"
    for _ in range(2):
        await beside.scans()
        assert beside.control == "terminal"
        assert beside.hub.entry(THREAD).holder_pid == TUI.pid, "which Close needs"
    assert THREAD not in beside.mirror._codex, "its history is the daemon's, and would come twice"

    beside.written_by(DAEMON)
    await beside.scans()
    assert (beside.control, beside.resumed) == ("none", 0)
    await beside.send()
    assert (beside.control, beside.resumed) == ("remote", 1)


@pytest.mark.parametrize(
    ("command", "has_tty", "server"),
    [
        ("/opt/codex app-server --listen unix://", False, True),
        ("/opt/codex -c features.host=true app-server", False, True),
        ("node /opt/bin/codex app-server", False, True),
        # One that somebody runs by hand.
        ("codex app-server --listen unix://", True, True),
        ("codex app-server", True, True),
        ("codex", True, False),
        ("codex -c model=x fix the app-server crash", True, False),
        ("codex --yolo fix app-server", True, False),
        ("codex app-server crashes on start", True, False),
        ("codex\0-c\0model=x\0fix the app-server crash", True, False),
    ],
)
def test_the_daemon_is_told_from_a_tui_by_what_it_was_started_as(
    command: str, has_tty: bool, server: bool
) -> None:
    """macOS gives a command line without its quotes, and a prompt can hold the word."""
    proc = Proc(4712, 1, TUI.start, command, has_tty)
    assert in_terminals((proc,)) == (() if server else (proc,))


async def test_a_tui_whose_prompt_speaks_of_the_app_server_has_its_thread(beside: Beside) -> None:
    command = "codex -c model=x fix the app-server crash"
    beside.written_by(Proc(4712, 1, TUI.start, command, True), DAEMON)
    assert await beside.opened() == ("terminal", "readonly")
    assert (await beside.refusal(), beside.resumed) == ("conflict", 0)
    assert beside.hub.entry(THREAD).holder_pid == 4712, "which Close needs"


async def test_a_thread_the_daemon_cannot_resume_is_not_the_device_s(
    beside: Beside, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fails(self: CodexDaemonSession) -> None:
        raise RcError("agent_unavailable", "no rollout found")

    await beside.opened()
    entry = beside.hub.entry(THREAD)
    with monkeypatch.context() as refusing:
        refusing.setattr(CodexDaemonSession, "start", fails)
        assert await beside.refusal() == "agent_unavailable"
    await beside.scans()
    assert (entry.runner, entry.session.held, beside.control) == (None, False, "none")

    await beside.send()
    assert (entry.session.held, beside.control) == (True, "remote")


async def test_a_tui_that_came_after_the_opening_is_found_before_the_thread_is_resumed(
    beside: Beside,
) -> None:
    assert await beside.opened() == ("none", "idle")
    await beside.send()
    await beside.harness.daemon.unload(THREAD)
    entry = beside.hub.entry(THREAD)
    while entry.runner is not None:
        await beside.harness.service.refresh()
    assert beside.control == "remote", "it is the device's until it is closed"

    beside.written_by(TUI)
    assert await beside.refusal() == "conflict"
    assert (beside.control, beside.resumed) == ("terminal", 1)
    beside.written_by()
    await beside.scans()
    assert beside.control == "remote"


async def test_the_daemon_is_no_terminal(beside: Beside) -> None:
    """It can still have the rollout of a thread open that it has put away."""
    beside.written_by(DAEMON)
    assert await beside.opened() == ("none", "idle")
    assert await beside.send() == {"accepted": "sent"}
    assert (beside.control, beside.resumed) == ("remote", 1)


async def test_nobody_looks_for_a_thread_the_daemon_has_loaded(beside: Beside) -> None:
    beside.harness.service._loaded.add(THREAD)
    beside.written_by(TUI)
    assert await beside.opened() == ("none", "idle")
    await beside.send()
    assert beside.terminals.looks == 0


async def test_a_thread_the_daemon_loads_during_the_look_is_the_daemon_s(beside: Beside) -> None:
    async def loads() -> None:
        beside.harness.service._loaded.add(THREAD)

    beside.written_by(TUI)
    beside.terminals.meanwhile = loads
    assert await beside.opened() == ("none", "idle")
    assert beside.terminals.looks == 1


async def test_a_thread_the_service_joined_during_the_look_is_not_resumed_again(
    beside: Beside,
) -> None:
    service, entry = beside.harness.service, beside.hub.entry(THREAD)

    async def joins() -> None:
        service._loaded.add(THREAD)
        await service._attach(entry)

    beside.terminals.meanwhile = joins
    assert await beside.send() == {"accepted": "sent"}
    assert (beside.control, beside.resumed) == ("remote", 1)


async def test_a_look_that_cannot_be_finished_resumes_nothing(beside: Beside) -> None:
    beside.terminals.complete = False
    assert await beside.opened() == ("none", "idle")
    assert (await beside.refusal(), beside.resumed) == ("timeout", 0)
    assert not beside.hub.entry(THREAD).session.held


async def test_what_the_tui_says_meanwhile_is_not_read_from_the_rollout(beside: Beside) -> None:
    beside.written_by(TUI)
    await beside.opened()
    written(beside.path, [spoken("u2", "UserMessage", "text", "Again", now_ms())], now_ms())
    beside.harness.frames.clear()
    await beside.scans()
    assert beside.harness.events("user_message") == []
    assert beside.control == "terminal"
