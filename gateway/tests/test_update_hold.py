"""Amendment A86: what starts work waits while its device is asked to update, and while it does."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway.connections import SlowClientError
from rc_gateway.devices import UPDATE_RUNNING
from rc_gateway.frames import CLOSE_UNAUTHORIZED
from rc_gateway.update_hold import HeldRequest

from .conftest import (
    HubRig,
    another_device,
    device_hello,
    drain_until,
    enroll_device,
    fake_app,
    fake_device,
    frames_of,
    session_summary,
)
from .update_hold_support import (
    BUILD,
    LONG,
    SESSION_ID,
    SETTLE,
    SOON,
    STARTS_WORK,
    accepted,
    asked,
    done,
    ids,
    installing,
    internal_send,
    next_frames,
    next_ids,
    next_refusal,
    next_request,
    nothing_is_held,
    refused,
    replies,
    request,
    rig_with_a_session,
    send,
    update_request,
)

BOTH_ASKERS = pytest.mark.parametrize("by", ["the gateway", "an app"])


# ---- asked ----


@BOTH_ASKERS
async def test_a_send_during_an_ask_reaches_the_device_right_after_the_refusal(
    tmp_path: Path, by: str
) -> None:
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig, by)

    await send(rig, "s1")
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []
    assert replies(rig) == []

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device) == ["s1"]

    await rig.hub.handle_device_frame(rig.device, done("s1", rig.app.id))
    assert [item["ok"] for item in replies(rig) if item["id"] == "s1"] == [True]
    await rig.hub.stop()


@pytest.mark.parametrize("kind", STARTS_WORK)
async def test_every_kind_of_request_that_starts_work_waits(tmp_path: Path, kind: str) -> None:
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig, "an app")

    await rig.hub.handle_app_frame(rig.app, request(rig, kind, "r1"))
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device) == ["r1"]
    await rig.hub.stop()


@pytest.mark.parametrize(
    "kind",
    [
        "session.stop",
        "session.approve",
        "session.answer",
        "session.set",
        "session.queue_remove",
        "session.history",
        "session.archive",
        "session.open",
        "device.agents",
        "device.upload",
        "terminal.input",
        "terminal.attach",
    ],
)
async def test_everything_else_goes_past_a_request_that_waits(tmp_path: Path, kind: str) -> None:
    """On the same socket too: a Stop must not wait behind the message before it."""
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig, "an app")

    await asyncio.wait_for(send(rig, "s1"), timeout=SOON)
    await rig.hub.handle_app_frame(rig.app, request(rig, kind, "r1"))
    assert ids(rig.device) == ["r1"]

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device) == ["s1"]
    await rig.hub.stop()


async def test_requests_that_waited_keep_their_order_whoever_sent_them(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    other = fake_app()
    await rig.hub.attach_app(other)
    ask = await asked(rig, "an app")

    await send(rig, "s1")
    await rig.hub.handle_app_frame(other, request(rig, "session.send", "s2"))
    connector = asyncio.create_task(internal_send(rig, "from a connected app"))
    await asyncio.sleep(SETTLE)
    await send(rig, "s4")

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    # Sent before those that waited were let go, and it may not overtake them.
    await send(rig, "s5")

    sent = await next_frames(rig.device, 5)
    assert [item["id"] for item in sent if item["from"] != sent[2]["from"]] == [
        "s1",
        "s2",
        "s4",
        "s5",
    ]
    assert sent[2]["text"] == "from a connected app"
    await rig.hub.handle_device_frame(rig.device, done(sent[2]["id"], sent[2]["from"]))
    assert (await connector).frame["ok"] is True
    await rig.hub.stop()


async def test_a_request_already_on_its_way_is_held_when_the_update_is_asked_for_first(
    tmp_path: Path,
) -> None:
    """It passed its checks while nothing held it; only its place behind the question counts."""
    rig = await rig_with_a_session(tmp_path)
    async with rig.hub._send_lock:
        asking = asyncio.create_task(rig.hub.ask_device(rig.device_id, update_request(rig), LONG))
        await asyncio.sleep(SETTLE)
        sending = asyncio.create_task(send(rig, "s1"))
        await asyncio.sleep(SETTLE)
    await sending

    (ask,) = await next_frames(rig.device, 1)
    assert ask["type"] == "device.update"
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []

    await rig.hub.handle_device_frame(rig.device, refused(ask))
    assert await next_ids(rig.device) == ["s1"]
    await asking
    await rig.hub.stop()


async def test_a_request_whose_turn_has_come_waits_on_behind_the_next_question(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path)
    first = await asked(rig, "an app")
    await send(rig, "s1")
    async with rig.hub._send_lock:
        asking = asyncio.create_task(rig.hub.ask_device(rig.device_id, update_request(rig), LONG))
        await asyncio.sleep(SETTLE)
        # Nothing holds the message for this moment, and it waits for the lock behind the question.
        await rig.hub.handle_device_frame(rig.device, refused(first))
        await asyncio.sleep(SETTLE)

    (second,) = await next_frames(rig.device, 1)
    assert second["type"] == "device.update"
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []

    await rig.hub.handle_device_frame(rig.device, refused(second))
    assert await next_ids(rig.device) == ["s1"]
    await asking
    await rig.hub.stop()


async def test_another_device_is_not_held(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    laptop = await another_device(rig)
    await asked(rig, "an app")

    await rig.hub.handle_app_frame(
        rig.app,
        {"type": "session.create", "id": "r1", "device_id": laptop.device_id, "agent": "claude"},
    )

    assert ids(laptop) == ["r1"]
    await rig.hub.stop()


# ---- accepted ----


@BOTH_ASKERS
async def test_a_send_during_an_update_reaches_the_device_that_comes_back_once_after_its_ack(
    tmp_path: Path, by: str
) -> None:
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig, by)
    await send(rig, "s1")
    await rig.hub.handle_device_frame(rig.device, accepted(ask))
    await send(rig, "s2")
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []

    await rig.hub.detach_device(rig.device)
    await asyncio.sleep(SETTLE)
    back = fake_device(rig.device_id)
    back.hold_until_greeted()
    await rig.hub.attach_device(back)
    assert await rig.hub.handle_device_hello(
        back,
        device_hello(client_build=BUILD, sessions=[session_summary(SESSION_ID, rig.device_id)]),
    )
    await back.greet({"type": "hello_ack"}, {"type": "preferences"})
    await asyncio.sleep(SETTLE)

    sent = [item for item in frames_of(back) if item["type"] != "session.history"]
    assert [item["type"] for item in sent] == [
        "hello_ack",
        "preferences",
        "session.send",
        "session.send",
    ]
    assert [item["id"] for item in sent[2:]] == ["s1", "s2"]
    assert frames_of(rig.device) == []
    assert [item for item in replies(rig) if item["id"] in ("s1", "s2")] == []
    await rig.hub.stop()


async def test_a_second_request_that_is_refused_leaves_the_hold_of_the_first(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path)
    await installing(rig)
    await send(rig, "s1")

    again = await asked(rig, "an app")
    await rig.hub.handle_device_frame(
        rig.device, refused(again, message="an update is already running")
    )
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []

    await rig.hub.handle_device_frame(rig.device, {"type": "update.failed", "message": "no space"})
    assert await next_ids(rig.device) == ["s1"]
    await rig.hub.stop()


async def test_a_refusal_leaves_the_hold_of_a_request_still_unanswered(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    first = await asked(rig, "the gateway")
    second = await asked(rig, "an app")
    await send(rig, "s1")

    await rig.hub.handle_device_frame(rig.device, refused(first))
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []

    await rig.hub.handle_device_frame(rig.device, refused(second))
    assert await next_ids(rig.device) == ["s1"]
    await rig.hub.stop()


# ---- every way a hold ends ----


async def refuse(rig: HubRig, ask: dict[str, Any]) -> None:
    await rig.hub.handle_device_frame(rig.device, refused(ask))


async def cannot_update(rig: HubRig, ask: dict[str, Any]) -> None:
    await rig.hub.handle_device_frame(rig.device, refused(ask, code="unsupported"))


async def never_answer(rig: HubRig, ask: dict[str, Any]) -> None:
    """Nothing: the request's own timeout ends it."""


async def fail_to_install(rig: HubRig, ask: dict[str, Any]) -> None:
    await rig.hub.handle_device_frame(rig.device, accepted(ask))
    await rig.hub.handle_device_frame(rig.device, {"type": "update.failed", "message": "no space"})


async def accept_and_stay(rig: HubRig, ask: dict[str, Any]) -> None:
    """The update's own timer ends it: the device neither leaves nor says that it failed."""
    await rig.hub.handle_device_frame(rig.device, accepted(ask))


@BOTH_ASKERS
@pytest.mark.parametrize(
    "ending", [refuse, cannot_update, never_answer, fail_to_install, accept_and_stay]
)
async def test_nothing_is_held_once_the_update_is_over(
    tmp_path: Path, by: str, ending: Callable[[HubRig, dict[str, Any]], Awaitable[None]]
) -> None:
    rig = await rig_with_a_session(tmp_path, request_timeout=0.3, update_timeout=0.3)
    ask = await asked(rig, by, timeout=0.3)
    await send(rig, "s1")
    await ending(rig, ask)

    assert await next_ids(rig.device) == ["s1"]
    await nothing_is_held(rig)
    await send(rig, "s2")
    assert ids(rig.device) == ["s2"]
    await rig.hub.stop()


async def leave_for_good(rig: HubRig) -> None:
    """The link drops and the grace runs out."""
    await rig.hub.detach_device(rig.device)


async def be_removed(rig: HubRig) -> None:
    assert await rig.hub.disconnect_device(rig.device_id, reason="device revoked")
    assert rig.device.close_code == CLOSE_UNAUTHORIZED
    await rig.hub.detach_device(rig.device)


async def be_removed_while_away(rig: HubRig) -> None:
    await rig.hub.detach_device(rig.device)
    assert await rig.hub.disconnect_device(rig.device_id, reason="device revoked") is False


async def fall_behind(rig: HubRig) -> None:
    """Its queue is full, so the gateway drops the link, which has no grace."""

    async def full(*_: Any, **__: Any) -> None:
        raise SlowClientError("send queue limit exceeded")

    rig.device.send = full  # type: ignore[method-assign]
    await rig.hub.handle_app_frame(rig.app, request(rig, "session.stop", "r1"))


@BOTH_ASKERS
@pytest.mark.parametrize("answer", ["accepted", "unanswered"])
@pytest.mark.parametrize("leave", [leave_for_good, be_removed, be_removed_while_away, fall_behind])
async def test_nothing_is_held_once_the_device_is_gone(
    tmp_path: Path, by: str, answer: str, leave: Callable[[HubRig], Awaitable[None]]
) -> None:
    rig = await rig_with_a_session(tmp_path, offline_grace=0.2, update_grace=0.2)
    ask = await asked(rig, by)
    if answer == "accepted":
        await rig.hub.handle_device_frame(rig.device, accepted(ask))
    await send(rig, "s1")
    await leave(rig)

    assert (await next_refusal(rig, "s1"))[0] == "device_offline"
    await nothing_is_held(rig)
    await asyncio.wait_for(send(rig, "s2"), timeout=SOON)
    assert (await next_refusal(rig, "s2"))[0] == "device_offline"
    await rig.hub.stop()


@BOTH_ASKERS
async def test_a_link_that_drops_before_the_answer_ends_the_hold_with_the_next_one(
    tmp_path: Path, by: str
) -> None:
    rig = await rig_with_a_session(tmp_path)
    await asked(rig, by)
    await send(rig, "s1")
    await rig.hub.detach_device(rig.device)
    await asyncio.sleep(SETTLE)
    back = fake_device(rig.device_id)
    await rig.hub.attach_device(back)

    assert await next_ids(back) == ["s1"]
    await nothing_is_held(rig)
    await rig.hub.stop()


@BOTH_ASKERS
async def test_a_send_while_the_device_is_away_stays_behind_one_held_before_it(
    tmp_path: Path, by: str
) -> None:
    rig = await rig_with_a_session(tmp_path)
    await installing(rig, by)
    await send(rig, "s1")
    await rig.hub.detach_device(rig.device)
    await asyncio.wait_for(send(rig, "s2"), timeout=SOON)

    back = fake_device(rig.device_id)
    await rig.hub.attach_device(back)
    assert await next_ids(back, 2) == ["s1", "s2"]
    await nothing_is_held(rig)
    await rig.hub.stop()


@BOTH_ASKERS
async def test_a_newer_link_ends_the_hold_of_the_one_it_replaces(tmp_path: Path, by: str) -> None:
    rig = await rig_with_a_session(tmp_path)
    await installing(rig, by)
    await send(rig, "s1")
    newer = fake_device(rig.device_id)
    await rig.hub.attach_device(newer)
    await rig.hub.detach_device(rig.device)

    assert await next_ids(newer) == ["s1"]
    assert frames_of(rig.device) == []
    await nothing_is_held(rig)
    await rig.hub.stop()


async def test_a_dropped_link_that_was_replaced_leaves_the_hold_of_the_newer_one(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path)
    older = rig.device
    rig.device = fake_device(rig.device_id)
    await rig.hub.attach_device(rig.device)
    await asked(rig, "the gateway")
    await send(rig, "s1")

    await rig.hub._drop_device(older)
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []
    await rig.hub.stop()


async def test_an_ask_that_is_cancelled_ends_its_hold(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    asking = asyncio.create_task(rig.hub.ask_device(rig.device_id, update_request(rig), LONG))
    await next_frames(rig.device, 1)
    await send(rig, "s1")

    asking.cancel()
    assert await next_ids(rig.device) == ["s1"]
    await nothing_is_held(rig)
    await rig.hub.stop()


async def test_an_ask_that_cannot_be_sent_holds_nothing(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    await rig.device.stop(code=1001)
    assert await rig.hub.ask_device(rig.device_id, update_request(rig), LONG) is None
    assert rig.hub._holds.keeps(rig.device_id) is False
    await rig.hub.stop()


async def test_a_request_that_takes_the_id_of_an_unanswered_update_ends_its_hold(
    tmp_path: Path,
) -> None:
    """The answer to the update would be read as the answer to the newer request."""
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig, "an app")
    await send(rig, "s1")
    await rig.hub.handle_app_frame(rig.app, request(rig, "session.stop", ask["id"]))

    assert sorted(await next_ids(rig.device, 2)) == sorted([ask["id"], "s1"])
    await nothing_is_held(rig)
    await rig.hub.stop()


@pytest.mark.parametrize("answer", ["refused", "accepted", "unanswered"])
async def test_an_app_that_asked_and_left_changes_nothing(tmp_path: Path, answer: str) -> None:
    rig = await rig_with_a_session(tmp_path, request_timeout=1.0)
    other = fake_app()
    await rig.hub.attach_app(other)
    ask = await asked(rig, "an app")
    await rig.hub.detach_app(rig.app)
    rig.app = other
    await send(rig, "s1")
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []

    if answer == "refused":
        await rig.hub.handle_device_frame(rig.device, refused(ask))
    if answer != "accepted":
        assert await next_ids(rig.device) == ["s1"]
        await nothing_is_held(rig)
        await rig.hub.stop()
        return
    await rig.hub.handle_device_frame(rig.device, accepted(ask))
    record = await rig.devices.get(rig.device_id)
    assert record is not None and record.update_state == UPDATE_RUNNING
    await asyncio.sleep(SETTLE)
    assert frames_of(rig.device) == []
    await rig.hub.stop()


# ---- the line ----


async def test_a_link_that_drops_behind_the_refusal_is_waited_for_by_what_was_held(
    tmp_path: Path,
) -> None:
    """The hold is over, and its line is not: the link's grace (A13) covers what is still in it."""
    rig = await rig_with_a_session(tmp_path, offline_grace=LONG)
    ask = await asked(rig)
    await send(rig, "s1")
    async with rig.hub._send_lock:
        await rig.hub.handle_device_frame(rig.device, refused(ask))
        await rig.hub.detach_device(rig.device)
        await asyncio.sleep(SETTLE)
    # One that comes now stays behind it, and its socket does not wait.
    await asyncio.wait_for(send(rig, "s2"), timeout=SOON)
    await asyncio.sleep(SETTLE)
    assert replies(rig) == []

    back = fake_device(rig.device_id)
    await rig.hub.attach_device(back)
    assert await next_ids(back, 2) == ["s1", "s2"]
    await nothing_is_held(rig)
    await rig.hub.stop()


async def test_a_request_that_cannot_be_sent_does_not_keep_back_the_next(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    ask = await asked(rig)

    async def fail(*_: Any) -> Any:
        raise RuntimeError("no such luck")

    broken = HeldRequest("admin", 100, SESSION_ID, 0.0, False, send=fail, refuse=fail)
    assert rig.hub._holds.add(rig.device_id, broken)
    await send(rig, "s1")
    await rig.hub.handle_device_frame(rig.device, refused(ask))

    assert await next_ids(rig.device) == ["s1"]
    assert broken.over.is_set()
    await nothing_is_held(rig)
    await rig.hub.stop()


async def test_a_gateway_that_stops_lets_go_of_what_waits(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    await asked(rig, "an app")
    await send(rig, "s1")
    (hold,) = rig.hub._holds._holds.values()
    (held,) = hold.line
    sender = hold.sender
    assert sender is not None

    await rig.hub.stop()
    await asyncio.sleep(0)
    assert held.over.is_set()
    assert sender.cancelled()
    assert frames_of(rig.device) == []
    await nothing_is_held(rig)


# ---- over the sockets ----


def test_a_hold_over_the_sockets(client: TestClient, auth: dict[str, str]) -> None:
    enrolled = enroll_device(client, auth)
    device_id = enrolled["device_id"]
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    hello = device_hello(sessions=[session_summary(SESSION_ID, device_id)])
    message = {"type": "session.send", "session_id": SESSION_ID, "text": "hi"}
    with client.websocket_connect("/ws/app", headers=auth) as app:
        drain_until(app, "hello")
        with client.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json(hello)
            drain_until(device, "preferences")
            app.send_json(
                {"type": "device.update", "id": "u1", "device_id": device_id, "build": BUILD}
            )
            ask = drain_until(device, "device.update")
            app.send_json({**message, "id": "s1"})
            app.send_json({"type": "session.stop", "id": "r1", "session_id": SESSION_ID})
            assert next_request(device)["id"] == "r1"

            device.send_json(accepted(ask))
            device.send_json({"type": "update.failed", "message": "no space"})
            assert next_request(device)["id"] == "s1"

            app.send_json(
                {"type": "device.update", "id": "u2", "device_id": device_id, "build": BUILD}
            )
            ask = drain_until(device, "device.update")
            device.send_json(accepted(ask))
            drain_until(app, "reply")
            app.send_json({**message, "id": "s2"})
        with client.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json(hello)
            assert device.receive_json()["type"] == "hello_ack"
            assert device.receive_json()["type"] == "preferences"
            assert next_request(device)["id"] == "s2"
