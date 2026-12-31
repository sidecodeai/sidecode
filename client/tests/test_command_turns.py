"""Whether a command's turn has begun when the command comes back (amendment A85).

The hub goes on with the queue behind a command when the agent is idle then. Codex answers a
compaction or a review and pi a prompt template or a skill before the turn of it begins, so each of
them waits for that; a command that begins none is given up waiting for.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.codex import commands as codex_commands
from rc_client.agents.pi import slash as pi_commands
from rc_client.agents.pi.adapter import PiRunner
from rc_client.agents.pi.terminal import PiTerminalSession
from rc_client.models import Session
from rc_client.registry import Registry
from rc_client.sessions.channel import SessionChannel
from tests.test_codex_commands import REQUEST, Bench, Recorder, bench, embedded
from tests.test_pi_commands import entry
from tests.test_pi_runner import SESSION

__all__ = ["bench"]

STARTED = {"turn": {"id": "turn-9"}}
COMPLETED = {"turn": {"id": "turn-9", "status": "completed"}}


async def during(command: Awaitable[None], begins: Awaitable[None]) -> None:
    """Run a command whose turn begins a moment after the agent has answered it."""
    running = asyncio.ensure_future(command)
    await asyncio.sleep(0.05)
    assert not running.done(), "it came back before its turn had begun"
    await begins
    await asyncio.wait_for(running, 1)


# ----------------------------------------------------------------------- Codex


@pytest.fixture
def patient(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(codex_commands, "TURN_BEGINS", 5.0)


@pytest.mark.parametrize("name", ["compact", "review"])
async def test_the_daemon_s_turn_has_begun(bench: Bench, patient: None, name: str) -> None:
    session = bench.session
    await during(
        session.command(name, None, REQUEST), session.notification("turn/started", STARTED)
    )
    assert session.busy


async def test_a_status_says_so_as_well(bench: Bench, patient: None) -> None:
    session = bench.session
    active = {"status": {"type": "active"}}
    begins = session.notification("thread/status/changed", active)
    await during(session.command("compact", None, REQUEST), begins)
    assert session.busy


async def test_a_command_the_daemon_begins_no_turn_for_is_over(bench: Bench) -> None:
    await bench.session.command("compact", None, REQUEST)
    assert not bench.session.busy


async def test_the_device_s_own_app_server_opens_the_turn_it_begins(tmp_path: Path) -> None:
    """Nothing was sent that opens it, and the apps have to be told that Codex is at work."""
    runner, recorder, _server, registry = embedded(tmp_path)
    try:
        begins = runner._on_notification("turn/started", STARTED)
        await during(runner.command("review", None, REQUEST), begins)
        assert (runner.busy, runner._turn_done.is_set()) == (True, False)
        [started] = recorder.events("turn_started")
        assert started["trigger"] == "remote"
        await runner._on_notification("turn/completed", COMPLETED)
        [ended] = recorder.events("turn_completed")
        assert ended["turn_id"] == started["turn_id"]
        assert (runner.busy, runner._turn_done.is_set()) == (False, True)
    finally:
        registry.close()


async def test_the_turn_of_a_message_is_opened_once(tmp_path: Path) -> None:
    runner, recorder, server, registry = embedded(tmp_path)
    server.replies["turn/start"] = STARTED
    try:
        await runner.send("go")
        await runner._on_notification("turn/started", STARTED)
        assert len(recorder.events("turn_started")) == 1
    finally:
        registry.close()


# -------------------------------------------------------------------------- pi

LISTED = {
    "commands": [
        entry("release-notes", "prompt", "/nowhere/n.md"),
        entry("skill:pdf-tables", "skill", "/nowhere/SKILL.md"),
        entry("llama", "extension", "<inline:llama.cpp>"),
    ]
}


class Pi:
    """A pi that takes everything it is sent, as its RPC child and as its extension's link."""

    async def command(self, name: str, **_: Any) -> dict[str, Any]:
        return LISTED if name in ("get_commands", "commands") else {}

    async def answer(self, *_: Any) -> None:
        return None


def child(channel: SessionChannel) -> PiRunner:
    runner = PiRunner(channel, binary="pi", cwd="/repo", session_id=SESSION)
    runner._process = Pi()  # type: ignore[assignment]
    return runner


def attached(channel: SessionChannel) -> PiTerminalSession:
    return PiTerminalSession(channel, Pi(), permission_mode="never")  # type: ignore[arg-type]


@pytest.fixture(params=[child, attached], ids=["its own child", "in a terminal"])
def pi(request: pytest.FixtureRequest, tmp_path: Path) -> Any:
    registry = Registry(tmp_path / "state.sqlite3")
    session = Session(session_id=SESSION, device_id="d1", agent="pi", cwd="/repo")
    registry.upsert_session(session)
    yield request.param(SessionChannel(registry, session, Recorder()))
    registry.close()


@pytest.mark.parametrize("name", ["release-notes", "skill:pdf-tables"])
async def test_pi_s_turn_has_begun(pi: PiRunner | PiTerminalSession, name: str) -> None:
    begins = pi._stream.event({"type": "agent_start"})
    await during(pi.command(name, "v1.2", REQUEST), begins)
    assert pi.busy


async def test_an_extension_s_command_may_begin_one(pi: PiRunner | PiTerminalSession) -> None:
    await during(pi.command("llama", None, REQUEST), pi._stream.event({"type": "agent_start"}))
    assert pi.busy


async def test_an_extension_s_command_that_begins_none_is_over(
    pi: PiRunner | PiTerminalSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pi_commands, "TURN_MAY_BEGIN", 0.01)
    await asyncio.wait_for(pi.command("llama", None, REQUEST), 1)
    assert not pi.busy


async def test_pi_s_compaction_waits_for_no_turn(pi: PiRunner | PiTerminalSession) -> None:
    await asyncio.wait_for(pi.command("compact", None, REQUEST), 0.5)
    assert not pi.busy
