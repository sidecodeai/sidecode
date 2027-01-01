"""Amendment A86: a message the person has confirmed goes out although the call ends meanwhile."""

from __future__ import annotations

from pathlib import Path

from ..conftest import session_summary
from ..update_hold_support import HOWEVER_IT_WAITS, Wait, come_back, next_work, work_for
from .fakes import FakeClock, until
from .harness import Harness, function_call, person_says, prepared, read_back
from .rig import MINE


async def reached_once(h: Harness) -> bool:
    """Whether the computer that is back gets the message, and gets it a single time."""
    rig = h.rig.hub
    assert work_for(rig.device) == []
    back = await come_back(rig, sessions=[session_summary(MINE, rig.device_id)])
    return len(await next_work(back)) == 1 and work_for(back) == []


@HOWEVER_IT_WAITS
async def test_the_person_presses_send_and_hangs_up(tmp_path: Path, wait: Wait) -> None:
    h, draft_id = await prepared(tmp_path, FakeClock())
    await wait(h.rig.hub)

    # One right behind the other, as a thumb does it.
    h.browser.command(type="draft.send", draft_id=draft_id)
    h.browser.command(type="hangup")
    await h.finished()
    assert await reached_once(h)
    await h.rig.hub.hub.stop()


@HOWEVER_IT_WAITS
async def test_the_person_says_yes_and_hangs_up(tmp_path: Path, wait: Wait) -> None:
    clock = FakeClock()
    h, draft_id = await prepared(tmp_path, clock)
    await read_back(h, clock)
    await person_says(h, "Yes.")
    await wait(h.rig.hub)

    h.upstream.push(function_call("confirm_send", {"draft_id": draft_id}, "c2"))
    await until(lambda: h.rig.drafts.pending() is None)
    await h.stop()
    assert await reached_once(h)
    await h.rig.hub.hub.stop()
