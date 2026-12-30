"""A resume the person takes back while it is being sent stays away (7.2).

Just after a restart its send waits a few seconds for the terminal's bridge, and may fail then.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from rc_client.errors import RcError, TerminalNotReady
from rc_client.sessions.resume import ResumeScheduler
from tests.test_claude_own_continue import MINUTE, Opened, reset_of
from tests.test_claude_own_continue import opened as opened
from tests.test_claude_subagents import mirrored as mirrored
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
