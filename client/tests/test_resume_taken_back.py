"""A resume the person takes back as it falls due stays away (7.2).

Its send may take seconds: just after a restart it waits for the terminal's bridge, and may fail
then. The resumes of other sessions that fell due with it wait for theirs meanwhile.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from rc_client.errors import RcError, TerminalNotReady
from rc_client.models import Session
from rc_client.sessions.hub import SessionEntry
from rc_client.sessions.limits import FIVE_HOURS, LimitStop
from rc_client.sessions.resume import ResumeScheduler
from tests.test_claude_own_continue import MINUTE, Opened, reset_of
from tests.test_claude_own_continue import opened as opened
from tests.test_claude_subagents import mirrored as mirrored
from tests.test_hub import FakeRunner
from tests.test_resume import HOUR, NOW, Harness
from tests.test_resume_count import ROWS, STOP, begun, fresh

TAKEN_BACK: dict[str, Callable[[ResumeScheduler], Awaitable[Any]]] = {
    "by a message": lambda resumes: resumes.cancelled_by_person("sess-1"),
    "in an app": lambda resumes: resumes.cancel_request({"session_id": "sess-1"}),
    "with the switch": lambda resumes: resumes.set_enabled(False),
}


@pytest.mark.parametrize("how", TAKEN_BACK)
@pytest.mark.parametrize(
    "failure",
    [TerminalNotReady("no bridge yet"), RcError("agent_unavailable", "claude is not installed")],
    ids=["to be tried again", "for good"],
)
async def test_a_resume_taken_back_while_it_is_sent_stays_away(
    opened: Opened, monkeypatch: pytest.MonkeyPatch, how: str, failure: RcError
) -> None:
    session = await begun(opened)
    await session.reads(fresh(STOP))
    hub, sending, release = session.harness.hub, asyncio.Event(), asyncio.Event()
    usual = hub.send

    async def fails(params: dict[str, Any], source: str) -> dict[str, Any]:
        sending.set()
        await release.wait()
        raise failure

    monkeypatch.setattr(hub, "send", fails)
    session.clock.now = reset_of(ROWS) + 2 * MINUTE
    firing = asyncio.create_task(hub.resumes.tick())
    await sending.wait()
    await TAKEN_BACK[how](hub.resumes)
    release.set()
    await firing
    monkeypatch.setattr(hub, "send", usual)
    session.clock.now += 2 * MINUTE
    await hub.resumes.tick()

    assert (session.pending, session.resumes()) == (None, ["scheduled", "fired"])
    assert session.sent == []


# ------------------------------------------------- two that fall due together


class Two(Harness):
    """Two sessions the same limit stopped, and a send to the first that takes its time."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.first, self.second = self.entry, self._another("sess-2")
        self.sent: list[str] = []
        self.sending, self.release = asyncio.Event(), asyncio.Event()
        self._usual = self.hub.send
        self.hub.send = self._send  # type: ignore[method-assign]

    def _another(self, session_id: str) -> SessionEntry:
        session = Session(session_id=session_id, device_id="dev-1", agent="claude", cwd="/repo")
        session.control = "remote"
        self.registry.upsert_session(session)
        entry = SessionEntry(session=session, channel=self.hub._channel(session))
        entry.runner = FakeRunner(entry.channel)
        self.hub.entries[session_id] = entry
        return entry

    async def _send(self, params: dict[str, Any], source: str = "remote") -> dict[str, Any]:
        if source == "resume":
            self.sent.append(params["session_id"])
        if params["session_id"] == "sess-1":
            self.sending.set()
            await self.release.wait()
        return await self._usual(params, source=source)

    async def ends(self, entry: SessionEntry, how: str, limit: LimitStop | None = None) -> None:
        assert isinstance(entry.runner, FakeRunner)
        entry.runner._busy = False
        await entry.channel.end_turn(how, 10, limit=limit)

    def steps(self) -> list[str]:
        """What the apps were told of the second's resume."""
        return [
            frame["event"]["status"]
            for frame in self.frames
            if frame.get("session_id") == "sess-2"
            and frame.get("type") == "session.event"
            and frame["event"]["kind"] == "resume"
        ]


async def _cancel(two: Two) -> None:
    await two.hub.resumes.cancel_request({"session_id": "sess-2"})


async def _move(two: Two) -> None:
    await two.hub.resumes.set_request({"session_id": "sess-2", "at": two.clock.now + HOUR})


async def _switch_off(two: Two) -> None:
    await two.hub.resumes.set_enabled(False)


async def _message_and_stop(two: Two) -> None:
    await two.hub.send({"session_id": "sess-2", "id": "m-1", "text": "do this instead"})
    await two.ends(two.second, "interrupted")


async def _leave(two: Two) -> None:
    """Nobody touches it."""


@pytest.mark.parametrize(
    ("act", "steps"),
    [
        (_cancel, ["scheduled", "cancelled"]),
        (_move, ["scheduled", "rescheduled"]),
        (_switch_off, ["scheduled", "cancelled"]),
        (_message_and_stop, ["scheduled", "cancelled"]),
        (_leave, ["scheduled", "fired"]),
    ],
    ids=["cancelled", "moved", "switched off", "a message and Stop", "left alone"],
)
async def test_a_resume_taken_back_before_its_turn_is_not_sent(
    tmp_path: Path, act: Callable[[Two], Awaitable[None]], steps: list[str]
) -> None:
    two = Two(tmp_path)
    await two.hub.resumes.set_enabled(True)
    for entry in (two.first, two.second):
        await two.ends(entry, "error", LimitStop(FIVE_HOURS, NOW + HOUR))
    two.clock.advance(HOUR + 2 * MINUTE)

    firing = asyncio.create_task(two.hub.resumes.tick())
    await two.sending.wait()
    await act(two)
    two.release.set()
    await firing
    two.close()

    assert two.sent == (["sess-1", "sess-2"] if act is _leave else ["sess-1"])
    assert two.steps() == steps
