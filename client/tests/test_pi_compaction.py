"""pi's compaction as work under way (amendment A85).

Its model call can take minutes. A moment after pi has taken the command it is a turn, so nobody
waits for it who should be answered: what is sent meanwhile is held, and Stop, a Close and a pi that
goes end it like any other turn. Both paths to pi are driven here, its own child and a terminal's.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.pi import adapter, stream, terminal
from rc_client.agents.pi.adapter import PiRunner
from rc_client.agents.pi.service import PiExtensionService
from rc_client.agents.pi.terminal import PiTerminalSession
from rc_client.errors import RcError
from rc_client.models import AgentInfo, Session
from rc_client.sessions.channel import SessionChannel
from rc_client.sessions.hub import SessionEntry
from tests.test_hub import build_hub

COMPACTED = "Context was compacted; earlier turns are summarised."


class Pi:
    """A pi that answers at once, but for a compaction, whose end is the test's to say.

    It stands in for the RPC child and for the link of the extension.
    """

    alive = True

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.messages: list[str] = []
        self.ends_on_abort = True
        self.compaction: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()

    async def command(self, name: str, **fields: Any) -> dict[str, Any]:
        self.asked.append(name)
        if name == "compact":
            assert fields["timeout"] is None, "it takes as long as it takes"
            return await self.compaction
        if name == "abort" and self.ends_on_abort:
            self.compaction.set_exception(RcError("bad_request", "Compaction cancelled"))
        if name in ("prompt", "send"):
            self.messages.append(str(fields.get("message") or fields.get("text")))
        return {}

    async def answer(self, *_: Any) -> None:
        return None

    async def close(self) -> None:
        self.compaction.cancel()

    def detach(self) -> None:
        self.compaction.cancel()


class Driven:
    """A hub with one idle session of pi's, and what it published."""

    def __init__(self, tmp_path: Path, in_a_terminal: bool) -> None:
        self.hub, self.frames, self.registry = build_hub(tmp_path)
        capabilities = ["interrupt", "queue", "steer", "commands", "queue_commands"]
        info = AgentInfo("pi", True, capabilities=capabilities, shared_interrupt=True)
        self.hub._agents = lambda: [info]
        session = Session("sess-1", "dev-1", "pi", "/repo", state="idle")
        session.control = "shared" if in_a_terminal else "remote"
        self.registry.upsert_session(session)
        channel = SessionChannel(self.registry, session, self.publish)
        self.entry = SessionEntry(session=session, channel=channel)
        self.hub.entries["sess-1"] = self.entry
        self.pi = Pi()
        self.runner: Any
        if in_a_terminal:
            self.runner = PiTerminalSession(
                channel,
                self.pi,  # type: ignore[arg-type]
                permission_mode="never",
                on_turn_end=self.turn_ended,
            )
        else:
            self.runner = PiRunner(
                channel, binary="pi", cwd="/repo", session_id="sess-1", on_turn_end=self.turn_ended
            )
            self.runner._process = self.pi
        self.entry.runner = self.runner

    async def publish(self, frame: dict[str, Any]) -> None:
        """A frame takes a moment to go out, in which others are at work."""
        await asyncio.sleep(0.001)
        await self.hub.publish(frame)

    async def turn_ended(self) -> None:
        self.hub.schedule_drain(self.entry)

    async def compact(self, request_id: str = "compact") -> None:
        """Ask for one as an app does, which is answered while pi is at work on it."""
        params = {"session_id": "sess-1", "id": request_id, "name": "compact"}
        async with asyncio.timeout(2):
            assert await self.hub.command(params) == {}
        assert self.runner.busy

    async def send(self, text: str) -> dict[str, Any]:
        async with asyncio.timeout(2):
            return await self.hub.send({"session_id": "sess-1", "id": text, "text": text})

    async def says(self, **event: Any) -> None:
        await self.runner._stream.event({"type": "compaction_end", "reason": "manual", **event})

    async def until(self, check: Callable[[], Any]) -> None:
        async with asyncio.timeout(2):
            while not check():
                await asyncio.sleep(0.002)

    def rows(self) -> list[tuple[str, str]]:
        """The conversation after the command's own bubble, a turn's end by how it ended."""
        events = [frame["event"] for frame in self.frames if frame.get("type") == "session.event"]
        shown = {"notice": "text", "error": "message", "turn_completed": "stop_reason"}
        return [(one["kind"], one[shown[one["kind"]]]) for one in events if one["kind"] in shown]


@pytest.fixture(params=[False, True], ids=["its own child", "in a terminal"])
async def driven(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Driven]:
    monkeypatch.setattr(stream, "COMPACTION_BEGINS", 0.02)
    built = Driven(tmp_path, request.param)
    yield built
    await built.hub.close()
    built.registry.close()


async def test_what_is_sent_meanwhile_waits_for_its_end(driven: Driven) -> None:
    await driven.compact()
    assert driven.entry.session.state == "running"
    assert (await driven.send("second"))["accepted"] == "queued"
    assert driven.pi.messages == [], "pi takes none now"
    with pytest.raises(RcError) as caught:
        await driven.compact("again")
    assert caught.value.code == "conflict"

    await driven.says(aborted=False)
    driven.pi.compaction.set_result({})
    await driven.until(lambda: driven.pi.messages)
    assert driven.rows() == [("notice", COMPACTED), ("turn_completed", "completed")]
    assert (driven.pi.messages, driven.entry.queue) == (["second"], [])


async def test_what_pi_refuses_at_once_is_the_answer(driven: Driven) -> None:
    driven.pi.compaction.set_exception(RcError("bad_request", "Nothing to compact"))
    with pytest.raises(RcError, match="Nothing to compact"):
        await driven.compact()
    assert (driven.rows(), driven.runner.busy) == ([], False)


async def test_what_goes_wrong_later_stands_below_it_and_the_queue_goes_on(driven: Driven) -> None:
    await driven.compact()
    await driven.send("second")
    if isinstance(driven.runner, PiRunner):
        await driven.says(errorMessage="Compaction failed: overloaded")
    driven.pi.compaction.set_exception(RcError("bad_request", "overloaded"))
    await driven.until(lambda: driven.pi.messages)
    assert driven.rows() == [("error", "overloaded"), ("turn_completed", "error")]
    assert driven.pi.messages == ["second"]


async def test_stop_ends_it(driven: Driven) -> None:
    await driven.compact()
    async with asyncio.timeout(2):
        await driven.hub.stop({"session_id": "sess-1"})
    assert driven.rows() == [("turn_completed", "interrupted")]
    assert driven.entry.session.state == "idle"


async def test_stop_does_not_leave_it_running_where_pi_goes_on(
    driven: Driven, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pi before 0.85 answers the abort and compacts on."""
    monkeypatch.setattr(adapter, "DRAIN_TIMEOUT", 0.05)
    monkeypatch.setattr(terminal, "DRAIN_TIMEOUT", 0.05)
    driven.pi.ends_on_abort = False
    await driven.compact()
    await driven.hub.stop({"session_id": "sess-1"})
    stopped = [("notice", "the agent did not stop in time"), ("turn_completed", "interrupted")]
    assert (driven.rows(), driven.entry.session.state) == (stopped, "idle")

    driven.pi.compaction.set_exception(RcError("bad_request", "overloaded"))
    await asyncio.sleep(0.02)
    assert driven.rows() == stopped, "nothing of it is left to say so"


async def test_a_pi_that_goes_ends_it_once(driven: Driven) -> None:
    """What it was asked fails in the moment in which the device sees that it has gone."""
    await driven.compact()
    driven.pi.compaction.set_exception(RcError("agent_unavailable", "pi exited"))
    await driven.runner.gone()
    [(kind, _), end] = driven.rows()
    assert (kind, end) == ("error", ("turn_completed", "error"))
    assert (driven.runner.busy, driven.entry.session.state) == (False, "idle")


async def test_what_pi_goes_on_with_is_a_turn_of_its_own(driven: Driven) -> None:
    """pi sends what the person has typed into its terminal meanwhile as a compaction ends."""
    await driven.compact()
    await driven.says(aborted=False)
    await driven.runner._stream.event({"type": "agent_start"})
    driven.pi.compaction.set_result({})
    await asyncio.sleep(0.02)
    assert driven.rows() == [("notice", COMPACTED), ("turn_completed", "completed")]
    assert driven.runner.busy
    assert await driven.send("second") == {"accepted": "steered"}


async def test_its_notice_stands_in_its_turn_though_the_answer_is_here_first(
    driven: Driven,
) -> None:
    await driven.compact()
    driven.pi.compaction.set_result({})
    await asyncio.sleep(0.02)
    await driven.says(aborted=False)
    assert driven.rows() == [("notice", COMPACTED), ("turn_completed", "completed")]


async def test_an_end_pi_does_not_report_is_taken_from_its_answer(
    driven: Driven, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stream, "END_REPORTED", 0.02)
    await driven.compact()
    driven.pi.compaction.set_result({})
    await driven.until(driven.rows)
    assert driven.rows() == [("turn_completed", "completed")]


async def test_one_pi_runs_during_a_turn_does_not_end_the_turn(driven: Driven) -> None:
    await driven.runner._stream.event({"type": "agent_start"})
    await driven.says(reason="threshold", aborted=False)
    assert (driven.rows(), driven.runner.busy) == ([("notice", COMPACTED)], True)


its_own_child = pytest.mark.parametrize("driven", [False], indirect=True, ids=["its own child"])


@its_own_child
async def test_a_terminal_s_pi_that_takes_the_session_ends_it(driven: Driven) -> None:
    await driven.compact()
    await PiExtensionService._give_way(driven.entry)
    [(kind, _), end] = driven.rows()
    assert (kind, end) == ("error", ("turn_completed", "error"))
    assert (driven.entry.runner, driven.entry.session.state) == (None, "idle")


@its_own_child
async def test_a_close_ends_it(driven: Driven) -> None:
    await driven.compact()
    await driven.send("second")
    async with asyncio.timeout(2):
        await driven.hub.archive({"session_id": "sess-1", "archived": True})
    session = driven.entry.session
    assert (session.state, session.turn, driven.entry.queue) == ("stopped", None, [])
    assert "abort" in driven.pi.asked
    assert driven.pi.messages == []
