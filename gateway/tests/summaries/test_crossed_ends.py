"""A74: an end that crosses with a call.

A call may just have come, the time it can wait may be up, or the work it waits for may be done, in
the very moment its account is disabled or the gateway stops. Either may then be heard first, so the
end comes in here at one turn of the loop after another. Whichever it is, nothing is asked for after
it, neither of a computer nor of the model, and nothing is left under way.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from rc_gateway.mcp.tools.waits import WAIT_DEFAULT_SECONDS
from rc_gateway.summaries.limits import OVERVIEW_SECONDS

from .fakes import FOLDER, OWNER, THIRD, Rig, done, settle, talking_rig, until

End = Callable[[Rig], Awaitable[None]]

#: From before a call hears of what it waited for until after it has acted on it.
TURNS = range(13)


async def disabled(rig: Rig) -> None:
    rig.service.end_account(OWNER)


async def stopped(rig: Rig) -> None:
    await rig.service.stop()


def named(value: object) -> str:
    return getattr(value, "__name__", str(value))


def asked(rig: Rig) -> tuple[int, int, int]:
    """How often the computers and the model were asked so far."""
    return len(rig.host.asks), len(rig.model.session_calls), len(rig.model.overview_calls)


async def is_the_last_thing(end: End, rig: Rig, turns: int) -> None:
    """Have the end come in so many turns from now, and see that nothing comes after it."""
    for _ in range(turns):
        await asyncio.sleep(0)
    by_then = asked(rig)
    await end(rig)
    for call in rig.calls:
        await done(call)
    await settle()
    assert (asked(rig), rig.model.active) == (by_then, 0)
    assert asyncio.all_tasks() == {asyncio.current_task()}


@pytest.mark.parametrize("end", [disabled, stopped], ids=named)
@pytest.mark.parametrize("turns", TURNS)
async def test_as_a_call_has_come(tmp_path: Path, turns: int, end: End) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER)
    call = rig.asking()
    # It is there, and has yet to find its sessions.
    await asyncio.sleep(0)
    await is_the_last_thing(end, rig, turns)
    assert (await done(call))["status"] == "updating"


@pytest.mark.parametrize("end", [disabled, stopped], ids=named)
@pytest.mark.parametrize("turns", TURNS)
async def test_as_a_call_can_wait_no_longer_for_the_real_overview(
    tmp_path: Path, turns: int, end: End
) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER, FOLDER)
    rig.say("the last word", session_id=THIRD)
    rig.model.holding["the last word"] = asyncio.Event()
    rig.model.overview_gate = asyncio.Event()
    rig.asking()
    await until(lambda: len(rig.model.session_calls) == 3)
    await settle()
    # Two summaries are there and the third is not, so an interim overview is due after this.
    wait = WAIT_DEFAULT_SECONDS - OVERVIEW_SECONDS
    passing = asyncio.create_task(rig.clock.advance(wait))
    await rig.clock.sleep(wait)
    await is_the_last_thing(end, rig, turns)
    await passing


@pytest.mark.parametrize("end", [disabled, stopped], ids=named)
@pytest.mark.parametrize("turns", TURNS)
async def test_as_the_work_a_call_waits_for_is_done(tmp_path: Path, turns: int, end: End) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER)
    rig.model.overview_gate = asyncio.Event()
    rig.asking()
    await until(lambda: len(rig.model.overview_calls) == 1)
    # That overview is being written when a third session appears, which another call has read. The
    # call waits for the one and then for the other, in a second piece of work.
    rig.open(THIRD)
    rig.say("a question", session_id=THIRD)
    rig.model.session_gate = asyncio.Event()
    rig.asking()
    await until(lambda: len(rig.model.session_calls) == 3)
    await settle()
    rig.model.overview_gate.set()
    await is_the_last_thing(end, rig, turns)
