"""Amendment A86: how long a request waits for its device's update, and how much may wait."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway import update_hold
from rc_gateway.app import build_state
from rc_gateway.budget import ACCOUNT_HELD_BYTES, HELD_BYTES
from rc_gateway.connections import DEVICE_QUEUE_CAP
from rc_gateway.update_hold import HOLD_SECONDS, MAX_HELD

from .conftest import (
    HubRig,
    another_device,
    device_hello,
    drain_until,
    enroll_device,
    fake_app,
    frames_of,
    make_config,
    session_summary,
)
from .update_hold_support import (
    BUILD,
    REFUSED,
    SENT_ON,
    SESSION_ID,
    SETTLE,
    SOON,
    Wait,
    asked,
    asked_to_update,
    away_to_update,
    come_back,
    done,
    ids,
    installing,
    internal_send,
    next_frames,
    next_ids,
    next_refusal,
    next_request,
    next_work,
    nothing_is_held,
    refused,
    replies,
    request,
    rig_with_a_session,
    send,
    work_for,
)

ROOT = Path(__file__).resolve().parents[2]
MIB = 1024 * 1024
#: The answer to a request that may wait no longer, or finds no room, in the device's own words.
UPDATING = ("agent_unavailable", "this device is updating; try again in a moment")
#: A text that takes more than a third of ``ROOM``, and less than half of it.
TEXT = "x" * 1000
ROOM = 3000


# ---- how long ----


@pytest.mark.parametrize("kind", SENT_ON)
async def test_a_message_or_a_new_session_is_sent_on_when_its_time_is_over(
    tmp_path: Path, kind: str
) -> None:
    """The device is there and says nothing: the request is sent on, and the device answers it."""
    rig = await rig_with_a_session(tmp_path, update_hold=0.4, update_brief_hold=0.1)
    await asked(rig)
    await asyncio.sleep(0.1)
    # The hold is still on for the second, which has a time of its own.
    for identifier in ("r1", "r2"):
        begun = time.monotonic()
        await rig.hub.handle_app_frame(rig.app, request(rig, kind, identifier))
        assert await next_ids(rig.device) == [identifier]
        assert time.monotonic() - begun >= 0.4
    assert replies(rig) == []
    await rig.hub.stop()


async def test_a_message_whose_time_is_over_while_the_device_is_away_is_answered_offline(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path, update_hold=0.6)
    await installing(rig)
    begun = time.monotonic()
    await send(rig, "s1")
    await rig.hub.detach_device(rig.device)

    assert (await next_refusal(rig, "s1"))[0] == "device_offline"
    assert time.monotonic() - begun >= 0.6
    assert rig.hub.device_online(rig.device_id) is True
    await rig.hub.stop()


@pytest.mark.parametrize("wait", [asked_to_update, installing, away_to_update])
@pytest.mark.parametrize("kind", REFUSED)
async def test_what_would_act_too_late_is_refused_in_time_wherever_it_stands(
    tmp_path: Path, kind: str, wait: Wait
) -> None:
    """A native app has told the person by then that it failed. The message before it waits on."""
    rig = await rig_with_a_session(tmp_path, update_brief_hold=0.3)
    await wait(rig)
    await send(rig, "s1")
    begun = time.monotonic()
    await rig.hub.handle_app_frame(rig.app, request(rig, kind, "r1"))

    assert await next_refusal(rig, "r1") == UPDATING
    assert time.monotonic() - begun >= 0.3
    assert work_for(rig.device) == []

    # It is never sent, also not with what waited beside it.
    back = await come_back(rig)
    assert await next_work(back) == ["s1"]
    await nothing_is_held(rig)
    assert work_for(back) == []
    await rig.hub.stop()


async def test_what_is_over_its_time_is_not_sent_although_the_hold_ends_just_then(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path, update_brief_hold=0.2)
    ask = await asked(rig, "an app")
    await rig.hub.handle_app_frame(rig.app, request(rig, "session.command", "c1"))
    # Nothing else runs meanwhile, so nobody has looked at the clock when the hold ends.
    time.sleep(0.25)
    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert rig.hub._holds._holds[rig.device_id].on is False

    assert await next_refusal(rig, "c1") == UPDATING
    await nothing_is_held(rig)
    assert frames_of(rig.device) == []
    await rig.hub.stop()


async def test_the_time_counts_from_the_arrival_and_covers_the_grace(tmp_path: Path) -> None:
    """It waited for the link first. What the grace took is not given to it again."""
    rig = await rig_with_a_session(tmp_path, update_brief_hold=1.0)
    await rig.hub.detach_device(rig.device)
    sending = asyncio.create_task(
        rig.hub.handle_app_frame(rig.app, request(rig, "session.command", "c1"))
    )
    await asyncio.sleep(1.1)
    assert not sending.done()

    begun = time.monotonic()
    await come_back(rig, updating=True)
    assert await next_refusal(rig, "c1") == UPDATING
    assert time.monotonic() - begun < 0.8
    await sending
    await rig.hub.stop()


# ---- how much ----


@pytest.mark.parametrize(
    ("bound", "value"), [("MAX_HELD", 2), ("ACCOUNT_HELD_BYTES", ROOM), ("HELD_BYTES", ROOM)]
)
async def test_a_request_that_finds_no_room_is_refused_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bound: str, value: int
) -> None:
    monkeypatch.setattr(update_hold, bound, value)
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)
    for identifier in ("s1", "s2"):
        await send(rig, identifier, text=TEXT)
    assert replies(rig) == []

    await asyncio.wait_for(send(rig, "s3", text=TEXT), timeout=SOON)
    await rig.hub.handle_app_frame(rig.app, request(rig, "session.stop", "r1"))
    # Nobody waited for anything: the Stop behind it is at the device.
    assert ids(rig.device) == ["r1"]
    (answer,) = replies(rig)
    assert (answer["id"], answer["error"]["code"], answer["error"]["message"]) == ("s3", *UPDATING)

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device, 2) == ["s1", "s2"]
    await nothing_is_held(rig)
    # The room is there again.
    await asked(rig)
    for identifier in ("s4", "s5"):
        await send(rig, identifier, text=TEXT)
    assert replies(rig) == []
    await rig.hub.stop()


async def test_one_account_leaves_room_for_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_hold, "ACCOUNT_HELD_BYTES", ROOM)
    rig = await rig_with_a_session(tmp_path)
    mallory = fake_app("mallory")
    await rig.hub.attach_app(mallory)
    hers = await another_device(rig, account="mallory")
    update = {"type": "device.update", "id": "u1", "device_id": hers.device_id, "build": BUILD}
    await rig.hub.handle_app_frame(mallory, update)
    for identifier in ("m1", "m2", "m3"):
        await rig.hub.handle_app_frame(
            mallory,
            {
                "type": "session.create",
                "id": identifier,
                "device_id": hers.device_id,
                "text": TEXT,
            },
        )
    assert [item["id"] for item in frames_of(mallory)] == ["m3"]

    ask = await asked(rig)
    await send(rig, "s1", text=TEXT)
    assert replies(rig) == []
    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device) == ["s1"]
    await rig.hub.stop()


async def by_voice(rig: HubRig, text: str) -> dict[str, Any]:
    return await rig.hub.send_session_as("admin", SESSION_ID, text)


async def by_a_connected_app(rig: HubRig, text: str) -> dict[str, Any]:
    return (await internal_send(rig, text)).frame


@pytest.mark.parametrize("message", [by_voice, by_a_connected_app])
async def test_what_comes_without_a_socket_takes_room_too(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    message: Callable[[HubRig, str], Awaitable[dict[str, Any]]],
) -> None:
    monkeypatch.setattr(update_hold, "ACCOUNT_HELD_BYTES", ROOM)
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)
    waiting = [asyncio.ensure_future(message(rig, TEXT)) for _ in range(2)]
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []

    await send(rig, "s1", text=TEXT)
    assert (await next_refusal(rig, "s1")) == UPDATING
    answer = await asyncio.wait_for(message(rig, TEXT), timeout=SOON)
    assert (answer["error"]["code"], answer["error"]["message"]) == UPDATING

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    for sent in await next_frames(rig.device, 2):
        await rig.hub.handle_device_frame(rig.device, done(sent["id"], sent["from"]))
    assert [item["ok"] for item in await asyncio.gather(*waiting)] == [True, True]
    await nothing_is_held(rig)
    await rig.hub.stop()


def test_what_a_message_carries_takes_the_room_over_the_sockets(
    client: TestClient, auth: dict[str, str]
) -> None:
    enrolled = enroll_device(client, auth)
    device_id = enrolled["device_id"]
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    message = {"type": "session.send", "session_id": SESSION_ID}
    with (
        client.websocket_connect("/ws/app", headers=auth) as app,
        client.websocket_connect("/ws/device", headers=headers) as device,
    ):
        drain_until(app, "hello")
        device.send_json(device_hello(sessions=[session_summary(SESSION_ID, device_id)]))
        drain_until(device, "preferences")
        app.send_json({"type": "device.update", "id": "u1", "device_id": device_id, "build": BUILD})
        ask = drain_until(device, "device.update")

        app.send_json({**message, "id": "s1", "text": "x" * (5 * MIB)})
        app.send_json({**message, "id": "s2", "text": "x" * (5 * MIB)})
        # One character outside the basic plane, and every other one takes four bytes as well.
        app.send_json({**message, "id": "s3", "text": "\U0001f642" + "x" * MIB})
        app.send_json({**message, "id": "s4", "text": "x" * MIB})
        for identifier in ("s2", "s3"):
            answer = drain_until(app, "reply")
            assert (answer["id"], answer["error"]["code"]) == (identifier, "agent_unavailable")

        device.send_json(refused(ask))
        assert [next_request(device)["id"] for _ in range(2)] == ["s1", "s4"]


# ---- the numbers ----


def test_the_web_app_hears_of_a_message_sent_on_late_before_it_gives_up() -> None:
    source = (ROOT / "web/src/lib/ws.ts").read_text(encoding="utf-8")
    given = re.search(r"REQUEST_TIMEOUT_MS = (\d+)_000;", source)
    assert given is not None
    assert int(given[1]) >= HOLD_SECONDS + 5


async def test_the_numbers_of_the_protocol_are_those_of_the_gateway(tmp_path: Path) -> None:
    hub = build_state(make_config(tmp_path)).hub
    assert (hub._holds._seconds, hub._holds._brief_seconds) == (60.0, 15.0)
    assert (hub._auto_update._pace.soon, hub._auto_update._pace.retry) == (600.0, 600.0)
    # A device that never answers holds what is sent to it back for one minute in eleven.
    assert hub._auto_update._pace.retry >= 10 * hub.request_timeout
    assert (ACCOUNT_HELD_BYTES, HELD_BYTES) == (8 * MIB, 64 * MIB)
    # All that waits for one device reaches its queue at once.
    assert MAX_HELD == 64
    assert MAX_HELD <= DEVICE_QUEUE_CAP // 4
    await hub.stop()
