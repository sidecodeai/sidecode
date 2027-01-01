"""Amendment A86: what becomes of a request that waits when whoever asked for it has gone."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from rc_gateway import hub
from rc_gateway.frames import TERMINAL_OPEN
from rc_gateway.mcp.tools.account import Account
from rc_gateway.state import GatewayState

from .conftest import HubRig, frames_of
from .update_hold_support import (
    HOWEVER_IT_WAITS,
    SESSION_ID,
    SETTLE,
    SOON,
    STARTS_WORK,
    Wait,
    asked,
    away_for_a_moment,
    come_back,
    done,
    internal_send,
    next_frames,
    next_ids,
    next_work,
    nothing_is_held,
    refused,
    request,
    rig_with_a_session,
    send,
    work_for,
)


async def give_up(task: asyncio.Task[Any]) -> None:
    await asyncio.sleep(SETTLE)
    assert not task.done()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


# ---- an app ----


@pytest.mark.parametrize("kind", [kind for kind in STARTS_WORK if kind != TERMINAL_OPEN])
async def test_what_the_person_sent_goes_out_although_the_app_has_left(
    tmp_path: Path, kind: str
) -> None:
    """No app sends anything again by itself, so it would be lost."""
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)
    await rig.hub.handle_app_frame(rig.app, request(rig, kind, "r1"))
    await rig.hub.detach_app(rig.app)

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device) == ["r1"]
    await rig.hub.stop()


async def test_a_terminal_is_not_opened_for_an_app_that_has_left(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)
    await rig.hub.handle_app_frame(rig.app, request(rig, TERMINAL_OPEN, "r1"))
    await rig.hub.detach_app(rig.app)

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    await nothing_is_held(rig)
    assert frames_of(rig.device) == []
    await rig.hub.stop()


async def test_a_request_whose_app_leaves_in_the_grace_of_its_device_is_not_sent(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path)
    await away_for_a_moment(rig)
    sending = asyncio.create_task(send(rig, "s1"))
    await asyncio.sleep(SETTLE)
    assert not sending.done()
    await rig.hub.detach_app(rig.app)

    back = await come_back(rig)
    await sending
    assert work_for(back) == []
    await rig.hub.stop()


# ---- the MCP connector ----


@HOWEVER_IT_WAITS
async def test_what_a_connected_app_gave_up_is_never_sent(tmp_path: Path, wait: Wait) -> None:
    """The assistant was told that it failed, and may have gone another way by now."""
    rig = await rig_with_a_session(tmp_path)
    await wait(rig)
    await give_up(asyncio.create_task(internal_send(rig, "never mind")))

    back = await come_back(rig)
    await nothing_is_held(rig)
    await asyncio.sleep(SETTLE)
    assert work_for(back) == []
    await rig.hub.stop()


@HOWEVER_IT_WAITS
async def test_a_tool_gives_its_request_up_at_its_own_limit(tmp_path: Path, wait: Wait) -> None:
    rig = await rig_with_a_session(tmp_path)
    await wait(rig)
    account = Account(cast(GatewayState, SimpleNamespace(hub=rig.hub)), "admin")
    message = {"type": "session.send", "session_id": SESSION_ID, "text": "never mind"}
    answer = await asyncio.wait_for(account.ask(message, seconds=SETTLE), timeout=SOON)
    assert answer.frame["error"]["code"] == "timeout"

    back = await come_back(rig)
    await nothing_is_held(rig)
    await asyncio.sleep(SETTLE)
    assert work_for(back) == []
    await rig.hub.stop()


# ---- the voice assistant ----


@HOWEVER_IT_WAITS
async def test_a_message_confirmed_by_voice_goes_out_once_although_the_call_has_ended(
    tmp_path: Path, wait: Wait
) -> None:
    rig = await rig_with_a_session(tmp_path)
    await wait(rig)
    await give_up(asyncio.create_task(rig.hub.send_session_as("admin", SESSION_ID, "go on")))

    back = await come_back(rig)
    (identifier,) = await next_work(back)
    (pending,) = [key for key in rig.hub._pending if key[1] == identifier]
    await rig.hub.handle_device_frame(back, done(identifier, pending[0]))
    await asyncio.sleep(SETTLE)
    assert work_for(back) == []
    assert rig.hub._confirmed == set()
    await rig.hub.stop()


async def test_a_gateway_that_stops_sends_no_confirmed_message(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    await asked(rig)
    await give_up(asyncio.create_task(rig.hub.send_session_as("admin", SESSION_ID, "go on")))
    (sending,) = rig.hub._confirmed

    await rig.hub.stop()
    with contextlib.suppress(asyncio.CancelledError):
        await asyncio.wait_for(sending, timeout=SOON)
    assert frames_of(rig.device) == []
    assert rig.hub._confirmed == set()


# ---- both, which have no socket ----


async def by_voice(rig: HubRig) -> dict[str, Any]:
    return await rig.hub.send_session_as("admin", SESSION_ID, "go on")


async def by_a_connected_app(rig: HubRig) -> dict[str, Any]:
    return (await internal_send(rig, "go on")).frame


@pytest.mark.parametrize("message", [by_voice, by_a_connected_app])
async def test_the_time_to_answer_begins_when_the_device_has_the_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    message: Callable[[HubRig], Awaitable[dict[str, Any]]],
) -> None:
    """It may wait for the update longer than a device is given to answer."""
    monkeypatch.setattr(hub, "REPLY_SLACK_SECONDS", 0.05)
    rig = await rig_with_a_session(tmp_path, request_timeout=0.6)
    ask = await asked(rig)
    waiting = asyncio.ensure_future(message(rig))
    await asyncio.sleep(0.9)
    assert not waiting.done()

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    (sent,) = await next_frames(rig.device, 1)
    await rig.hub.handle_device_frame(rig.device, done(sent["id"], sent["from"]))
    assert (await asyncio.wait_for(waiting, timeout=SOON))["ok"] is True
    await rig.hub.stop()
