"""Amendment A39: closing a session the device drives, then the Archive."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from rc_client import attachments
from rc_client.agents.claude.adapter import ClaudeRunner
from rc_client.errors import RcError
from rc_client.models import AgentInfo, Session
from rc_client.sessions import ending
from rc_client.sessions import hub as hub_module
from tests.helpers import drained
from tests.test_app_defects import StubSDK, claude_runner
from tests.test_hub import FakeRunner, add_session, build_hub
from tests.test_pi_runner import build as build_pi

SHOT = {"name": "shot.png", "mime": "image/png", "data_base64": "aGVsbG8="}


def summaries(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every `session.updated` the hub published, in order."""
    return [frame["session"] for frame in frames if frame.get("type") == "session.updated"]


class RevivingRunner(FakeRunner):
    """A runner whose agent speaks its last while the close is under way.

    This is A15 arriving mid-close: a turn ends, a status goes idle, and the
    channel is asked to take the session out of the Archive.
    """

    async def shutdown(self) -> None:
        self.channel.session.archived = True
        await self.channel.revive()
        await super().shutdown()


class ClosingSDK(StubSDK):
    """The SDK client, counting the disconnect whose transport ends the CLI."""

    def __init__(self) -> None:
        super().__init__()
        self.disconnects = 0

    async def disconnect(self) -> None:
        self.disconnects += 1


class StuckRunner(FakeRunner):
    """An agent that takes long to die."""

    def __init__(self, channel: Any) -> None:
        super().__init__(channel)
        self.dies = asyncio.Event()

    async def shutdown(self) -> None:
        await self.dies.wait()
        await super().shutdown()


class DeafRunner(FakeRunner):
    """An agent whose turn does not stop."""

    async def interrupt(self) -> bool:
        await super().interrupt()
        return await asyncio.Event().wait()


class SlowRunner(FakeRunner):
    """An agent that is asked twice before its turn stops, and takes a moment to go."""

    def __init__(self, channel: Any) -> None:
        super().__init__(channel)
        self.asked = asyncio.Event()
        self.stopped = asyncio.Event()

    async def interrupt(self) -> bool:
        if not self.asked.is_set():
            self.asked.set()
            await self.stopped.wait()
        self.stopped.set()
        return await super().interrupt()

    async def shutdown(self) -> None:
        for _ in range(10):
            await asyncio.sleep(0)
        await super().shutdown()


class DeadRunner(FakeRunner):
    """An agent that heeds the first Stop, and is gone when the second one is waited for."""

    def __init__(self, channel: Any) -> None:
        super().__init__(channel)
        self._busy = True
        self.stops = 0
        self.given_up = asyncio.Event()

    async def interrupt(self) -> bool:
        self.stops += 1
        if self.stops > 1:
            await self.given_up.wait()
        return True


class DrainingRunner(FakeRunner):
    """An agent whose interrupted turn ends as a real one does: by draining the queue."""

    def __init__(self, channel: Any, on_turn_end: Callable[[], Awaitable[None]]) -> None:
        super().__init__(channel)
        self.on_turn_end = on_turn_end

    async def interrupt(self) -> bool:
        await super().interrupt()
        await self.on_turn_end()
        # The drain the turn's end scheduled runs while the session closes.
        await asyncio.sleep(0)
        return True


# --------------------------------------------------------------- the hub


async def test_closing_a_working_session_stops_it_and_says_so_once(tmp_path: Path) -> None:
    hub, frames, registry = build_hub(tmp_path)
    entry = add_session(hub)
    runner = entry.runner
    assert isinstance(runner, FakeRunner)
    await hub.send({"id": "req-1", "session_id": "sess-1", "text": "go", "mode": "auto"})
    assert runner.busy is True
    before = len(summaries(frames))

    result = await hub.archive({"session_id": "sess-1", "archived": True})

    assert runner.order == ["interrupt", "shutdown", "close"]
    assert entry.runner is None
    session = result["session"]
    assert (session["archived"], session["control"], session["state"]) == (True, "none", "stopped")
    assert session["turn"] is None
    assert session["state_detail"] is None
    # One publish for the whole close: the row goes from working to closed and
    # archived in a single step.
    assert summaries(frames)[before:] == [session]
    registry.close()


async def test_closing_discards_the_held_messages_instead_of_starting_them(
    tmp_path: Path,
) -> None:
    """The interrupted turn's end once drained a held message as the session closed."""
    hub, frames, registry = build_hub(tmp_path)
    entry = add_session(hub)

    async def on_turn_end() -> None:
        hub.schedule_drain(entry)

    runner = DrainingRunner(entry.channel, on_turn_end)
    entry.runner = runner
    await hub.send({"id": "req-1", "session_id": "sess-1", "text": "go"})
    await hub.send({"id": "req-2", "session_id": "sess-1", "text": "later", "mode": "queue"})
    [held] = entry.queue
    held["written"] = attachments.materialise("sess-1", [SHOT])
    folder = Path(held["written"][0].path).parent

    result = await hub.archive({"session_id": "sess-1", "archived": True})
    await drained(entry)

    assert runner.sent == ["go"], "the held message never became a turn"
    assert entry.queue == []
    assert not folder.exists()
    queues = [
        frame["event"]["pending"]
        for frame in frames
        if frame.get("type") == "session.event" and frame["event"]["kind"] == "queue"
    ]
    assert queues[-1] == []
    session = result["session"]
    assert (session["archived"], session["state"], session["queued"]) == (True, "stopped", 0)
    assert summaries(frames)[-1] == session
    registry.close()


async def test_a_drain_under_way_is_stopped_by_the_close_and_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The drain had taken the held message and was writing its files.

    Let go on, it would say the message and an error on the archived session.
    """
    hub, frames, registry = build_hub(tmp_path)
    entry = add_session(hub)
    runner = ClaudeRunner(entry.channel, binary=None, cwd=str(tmp_path), session_id="sess-1")
    sdk = StubSDK()
    runner._client = sdk  # type: ignore[assignment]
    entry.runner = runner
    runner._turn_done.clear()
    await hub.send(
        {"id": "req-x", "session_id": "sess-1", "text": "x", "attachments": [SHOT], "mode": "queue"}
    )
    writing, release, written = threading.Event(), threading.Event(), threading.Event()
    materialise = attachments.materialise

    def slow(session_id: str, uploads: list[dict[str, Any]]) -> list[attachments.Attachment]:
        writing.set()
        release.wait(5)
        try:
            return materialise(session_id, uploads)
        finally:
            written.set()

    monkeypatch.setattr(attachments, "materialise", slow)
    runner._turn_done.set()
    hub.schedule_drain(entry)
    await asyncio.to_thread(writing.wait, 5)

    closing = asyncio.create_task(hub.archive({"session_id": "sess-1", "archived": True}))
    await asyncio.sleep(0.05)
    release.set()
    result = await asyncio.wait_for(closing, timeout=5)
    await drained(entry)
    # The thread cannot be stopped: whatever it wrote has to have been taken back.
    await asyncio.to_thread(written.wait, 5)

    assert result["session"]["archived"] is True
    assert sdk.prompts == []
    kinds = [frame["event"]["kind"] for frame in frames if frame.get("type") == "session.event"]
    assert "user_message" not in kinds
    assert "error" not in kinds
    folder = attachments.state_root() / "sess-1"
    assert [path for path in folder.rglob("*") if path.is_file()] == []
    registry.close()


async def test_closing_an_idle_session_interrupts_nothing(tmp_path: Path) -> None:
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    runner = entry.runner
    assert isinstance(runner, FakeRunner)

    await hub.archive({"session_id": "sess-1", "archived": True})

    assert runner.order == ["shutdown", "close"]
    assert entry.session.archived is True
    registry.close()


async def test_a_revive_racing_the_close_changes_nothing(tmp_path: Path) -> None:
    hub, frames, registry = build_hub(tmp_path)
    entry = add_session(hub)
    entry.runner = RevivingRunner(entry.channel)
    before = len(summaries(frames))

    result = await hub.archive({"session_id": "sess-1", "archived": True})

    assert result["session"]["archived"] is True
    assert (entry.session.archived, entry.session.state) == (True, "stopped")
    assert summaries(frames)[before:] == [result["session"]]
    registry.close()


async def test_a_second_close_leaves_the_next_message_its_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both came before the first was over, and the message right after that."""
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    gone = entry.runner = DeadRunner(entry.channel)
    newer = FakeRunner(entry.channel)

    async def build(*_: Any, **__: Any) -> FakeRunner:
        return newer

    monkeypatch.setattr(hub, "_build_runner", build)
    close = {"session_id": "sess-1", "archived": True}
    first, second = (asyncio.create_task(hub.archive(close)) for _ in range(2))
    await first
    sent = await hub.send({"id": "req-1", "session_id": "sess-1", "text": "go"})
    gone.given_up.set()
    await second

    assert sent == {"accepted": "sent"}
    assert entry.runner is newer, "it would work on with nobody to stop it"
    assert (entry.session.archived, newer.order) == (False, [])
    registry.close()


async def test_an_agent_that_will_not_die_is_let_go_of_anyway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its end is not cut off either: it goes on after the reply."""
    monkeypatch.setattr(hub_module, "CLOSE_TIMEOUT", 0.05)
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    runner = entry.runner = StuckRunner(entry.channel)

    result = await hub.archive({"session_id": "sess-1", "archived": True})

    assert hub.entry("sess-1").runner is None
    session = result["session"]
    assert (session["archived"], session["control"], session["state"]) == (True, "none", "stopped")
    assert runner.order == []
    runner.dies.set()
    await asyncio.sleep(0.01)
    assert runner.order == ["shutdown", "close"]
    registry.close()


async def test_a_message_after_a_late_close_waits_until_the_agent_has_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The end of the old runner would cut the new one off from the agent they share."""
    monkeypatch.setattr(hub_module, "CLOSE_TIMEOUT", 0.05)
    monkeypatch.setattr(ending, "LEAVING_WAIT", 0.05)
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    old = entry.runner = StuckRunner(entry.channel)
    new = FakeRunner(entry.channel)

    async def build(*args: Any, **kwargs: Any) -> FakeRunner:
        assert old.order == ["shutdown", "close"]
        return new

    monkeypatch.setattr(hub, "_build_runner", build)
    await hub.archive({"session_id": "sess-1", "archived": True})

    with pytest.raises(RcError, match=ending.STILL_CLOSING) as refused:
        await hub.send({"id": "req-1", "session_id": "sess-1", "text": "go"})
    assert refused.value.code == "conflict"
    assert (hub.entry("sess-1").runner, entry.session.archived) == (None, True)

    monkeypatch.setattr(ending, "LEAVING_WAIT", 5.0)
    sending = asyncio.create_task(hub.send({"id": "req-2", "session_id": "sess-1", "text": "go"}))
    await asyncio.sleep(0.01)
    assert not sending.done()
    old.dies.set()
    assert await sending == {"accepted": "sent"}
    assert (entry.runner, entry.leaving) == (new, None)
    registry.close()


async def test_a_session_deleted_while_its_agent_starts_leaves_no_agent_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub, frames, registry = build_hub(tmp_path)
    entry = add_session(hub)
    entry.runner = None
    entry.session.control = "none"
    runner = FakeRunner(entry.channel)
    starts, up = asyncio.Event(), asyncio.Event()

    async def start() -> None:
        starts.set()
        await up.wait()

    async def build(*args: Any, **kwargs: Any) -> FakeRunner:
        return runner

    monkeypatch.setattr(runner, "start", start)
    monkeypatch.setattr(hub, "_build_runner", build)
    sending = asyncio.create_task(hub.send({"id": "req-1", "session_id": "sess-1", "text": "go"}))
    await starts.wait()
    await hub.delete({"session_id": "sess-1"})
    told = len(frames)
    up.set()

    with pytest.raises(RcError, match="the session was deleted") as refused:
        await sending
    assert refused.value.code == "not_found"
    assert runner.order == ["close"]
    assert len(frames) == told, "nothing more is said of a session that is gone"
    registry.close()


async def test_an_agent_whose_turn_does_not_stop_is_ended_all_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Left alone, it would work on in a session that the apps show as closed."""
    monkeypatch.setattr(hub_module, "CLOSE_TIMEOUT", 0.05)
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    runner = entry.runner = DeafRunner(entry.channel)
    await hub.send({"id": "req-1", "session_id": "sess-1", "text": "go"})

    result = await hub.archive({"session_id": "sess-1", "archived": True})
    await asyncio.sleep(0.01)

    assert runner.order == ["interrupt", "shutdown", "close"]
    assert (result["session"]["archived"], result["session"]["state"]) == (True, "stopped")
    registry.close()


async def test_a_message_that_waits_for_the_turn_to_stop_is_refused_by_the_close(
    tmp_path: Path,
) -> None:
    """The close ends that turn, and the agent with it: the message must not start another."""
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    runner = entry.runner = SlowRunner(entry.channel)
    await hub.send({"id": "req-1", "session_id": "sess-1", "text": "go"})
    instead = {"id": "req-2", "session_id": "sess-1", "text": "instead", "mode": "interrupt"}
    sending = asyncio.create_task(hub.send(instead))
    await runner.asked.wait()

    result = await hub.archive({"session_id": "sess-1", "archived": True})

    with pytest.raises(RcError, match="the session was closed") as refused:
        await sending
    assert refused.value.code == "conflict"
    assert (runner.sent, entry.queue) == (["go"], [])
    assert (result["session"]["archived"], result["session"]["state"]) == (True, "stopped")
    registry.close()


async def test_an_antigravity_session_held_with_no_process_is_let_go_of(tmp_path: Path) -> None:
    """A58: `agy` stopped while it was idle, and Close is what ends the device's hold on it.

    A terminal's `agy` is not the device's to close, so the agent does not list the capability,
    and this is no terminal's. `test_held_sessions.py` closes such a Claude Code session.
    """
    hub, frames, registry = build_hub(tmp_path)
    hub._agents = lambda: [AgentInfo(agent="antigravity", available=True)]
    entry = hub.register_mirrored(
        Session(
            session_id="agy-1",
            device_id="dev-1",
            agent="antigravity",
            cwd="/repo",
            state="idle",
            origin="remote",
            control="remote",
            held=True,
        )
    )

    result = await hub.archive({"session_id": "agy-1", "archived": True})

    session = result["session"]
    assert (session["archived"], session["control"], session["state"]) == (True, "none", "stopped")
    assert entry.session.held is False
    assert summaries(frames)[-1] == session
    registry.close()


async def test_unarchiving_only_clears_the_flag(tmp_path: Path) -> None:
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    await hub.archive({"session_id": "sess-1", "archived": True})

    result = await hub.archive({"session_id": "sess-1", "archived": False})

    assert result["session"]["archived"] is False
    # Nothing is started by clearing the flag: a message is what resumes it.
    assert hub.entry("sess-1").runner is None
    assert (entry.session.control, entry.session.state) == ("none", "stopped")
    registry.close()


async def test_a_session_closed_while_archived_stays_archived(tmp_path: Path) -> None:
    """The channel's guard, on its own: a close in flight owns the flag."""
    hub, frames, registry = build_hub(tmp_path)
    entry = add_session(hub)
    entry.session.archived = True
    entry.channel.closing = True
    before = len(summaries(frames))

    await entry.channel.revive()

    assert entry.session.archived is True
    assert summaries(frames)[before:] == []
    registry.close()


# ------------------------------------------------------- the agents' own end


async def test_closing_a_claude_session_ends_the_cli(tmp_path: Path) -> None:
    frames: list[dict[str, Any]] = []
    runner = claude_runner(tmp_path, frames)
    sdk = ClosingSDK()
    runner._client = sdk  # type: ignore[assignment]

    await runner.shutdown()

    assert sdk.disconnects == 1
    assert runner._client is None
    runner.channel.registry.close()


async def test_closing_a_pi_session_ends_the_process(tmp_path: Path) -> None:
    runner, _, _ = build_pi(tmp_path, "turn")
    await runner.start()
    process = runner._process
    assert process is not None
    running = process.alive

    await runner.shutdown()

    assert (running, process.alive) == (True, False)
    runner.channel.registry.close()
