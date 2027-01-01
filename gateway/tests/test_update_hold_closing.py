"""Amendment A86: a Close takes what waits for its session out of the line. A Stop does not."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from .conftest import HubRig, frames_of
from .update_hold_support import (
    OTHER_SESSION_ID,
    SETTLE,
    SOON,
    asked,
    come_back,
    ids,
    installing,
    internal_send,
    next_ids,
    next_refusal,
    next_refusals,
    nothing_is_held,
    refused,
    replies,
    request,
    rig_with_a_session,
    send,
    work_for,
)

#: The answer to what waited for a session that is closed.
CLOSED = ("conflict", "the session was closed")


async def close(rig: HubRig, identifier: str = "close") -> None:
    await rig.hub.handle_app_frame(
        rig.app, request(rig, "session.archive", identifier, archived=True)
    )


async def test_a_close_takes_what_waits_for_its_session_out_of_the_line(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)
    kinds = ["session.send", "session.command", "session.takeover"]
    for kind in kinds:
        await rig.hub.handle_app_frame(rig.app, request(rig, kind, kind))

    await close(rig)
    assert ids(rig.device) == ["close"]
    assert await next_refusals(rig, kinds) == [CLOSED] * 3

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    await nothing_is_held(rig)
    assert frames_of(rig.device) == []
    await rig.hub.stop()


async def test_a_close_leaves_what_is_for_another_session_or_for_none(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)
    await send(rig, "s1", session_id=OTHER_SESSION_ID)
    for kind in ("session.create", "terminal.open"):
        await rig.hub.handle_app_frame(rig.app, request(rig, kind, kind))
    await send(rig, "s2")

    await close(rig)
    assert await next_refusal(rig, "s2") == CLOSED
    assert ids(rig.device) == ["close"]
    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device, 3) == ["s1", "session.create", "terminal.open"]
    assert replies(rig) == []
    await rig.hub.stop()


@pytest.mark.parametrize(
    ("kind", "fields"),
    [("session.stop", {}), ("session.archive", {"archived": False}), ("session.archive", {})],
)
async def test_what_does_not_close_the_session_takes_nothing_out(
    tmp_path: Path, kind: str, fields: dict[str, Any]
) -> None:
    """A Stop is for what runs. A message that has not arrived yet is carried out behind it."""
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)
    await send(rig, "s1")
    await rig.hub.handle_app_frame(rig.app, request(rig, kind, "r1", **fields))
    assert ids(rig.device) == ["r1"]

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device) == ["s1"]
    assert replies(rig) == []
    await rig.hub.stop()


async def test_a_message_whose_turn_has_come_is_not_sent_behind_the_close(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)
    await send(rig, "s1")
    async with rig.hub._send_lock:
        closing = asyncio.create_task(close(rig))
        await asyncio.sleep(SETTLE)
        # Nothing holds the message any more, and it waits for the same lock behind the Close.
        await rig.hub.handle_device_frame(rig.device, refused(ask))
        await asyncio.sleep(SETTLE)
    await closing

    assert await next_refusal(rig, "s1") == CLOSED
    await nothing_is_held(rig)
    assert ids(rig.device) == ["close"]
    await rig.hub.stop()


async def test_a_close_that_waits_for_the_device_goes_before_the_message(tmp_path: Path) -> None:
    """The message, then the link drops, then the Close: the device must not read it behind that."""
    rig = await rig_with_a_session(tmp_path)
    await installing(rig)
    await send(rig, "s1")
    await rig.hub.detach_device(rig.device)
    closing = asyncio.create_task(close(rig))
    await asyncio.sleep(SETTLE)
    assert not closing.done()

    back = await come_back(rig)
    await closing
    assert await next_refusal(rig, "s1") == CLOSED
    await nothing_is_held(rig)
    sent = [item["id"] for item in frames_of(back) if item["type"] != "session.history"]
    assert sent == ["close"]
    await rig.hub.stop()


async def test_a_close_that_never_reached_the_device_refuses_nothing_as_closed(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path, update_grace=0.3)
    await installing(rig)
    await send(rig, "s1")
    await rig.hub.detach_device(rig.device)
    await asyncio.wait_for(close(rig), timeout=SOON)

    answers = await next_refusals(rig, ["s1", "close"])
    assert [code for code, _ in answers] == ["device_offline", "device_offline"]
    await rig.hub.stop()


async def test_a_connected_app_hears_that_the_session_was_closed(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    await asked(rig)
    waiting = asyncio.create_task(internal_send(rig, "from a connected app"))
    await asyncio.sleep(SETTLE)
    await close(rig)

    answer = await asyncio.wait_for(waiting, timeout=SOON)
    assert (answer.frame["error"]["code"], answer.frame["error"]["message"]) == CLOSED
    # The gateway's words, not the computer's (A71).
    assert answer.from_device is False
    assert work_for(rig.device) == []
    await rig.hub.stop()
