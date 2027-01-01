"""Amendment A86: a device that is back in the middle of its update says so (``hello.updating``)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway.devices import UPDATE_FAILED, UPDATE_IDLE, UPDATE_RUNNING

from .conftest import (
    HubRig,
    device_hello,
    drain_until,
    enroll_device,
    frames_of,
    session_summary,
)
from .update_hold_support import (
    BUILD,
    OLD_BUILD,
    SESSION_ID,
    SETTLE,
    SOON,
    accepted,
    away_to_update,
    come_back,
    installing,
    next_request,
    next_work,
    nothing_is_held,
    restart,
    rig_with_a_session,
    send,
    work_for,
)


async def update_state(rig: HubRig) -> str:
    record = await rig.devices.get(rig.device_id)
    assert record is not None
    return record.update_state


def announced(rig: HubRig) -> list[str]:
    """The states the app was told the device's update is in, in order."""
    updates = [item for item in frames_of(rig.app) if item["type"] == "device.updated"]
    return [item["device"]["update_state"] for item in updates]


# ---- it goes on ----


async def test_a_link_that_drops_while_the_device_installs_changes_nothing(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path)
    await installing(rig)
    await send(rig, "s1")
    timer = rig.hub._updates[rig.device_id]
    await rig.hub.detach_device(rig.device)
    frames_of(rig.app)

    back = await come_back(rig, updating=True, client_build=OLD_BUILD)
    await send(rig, "s2")
    await asyncio.sleep(SETTLE)
    assert work_for(back) == []
    assert await update_state(rig) == UPDATE_RUNNING
    assert announced(rig) == [UPDATE_RUNNING]
    # The 300 s run on. They do not begin again with every link.
    assert rig.hub._updates[rig.device_id] is timer
    assert not timer.done()

    # The next client is there: its hello is what the update was for.
    await rig.hub.detach_device(back)
    newer = await come_back(rig, client_build=BUILD)
    assert await next_work(newer, 2) == ["s1", "s2"]
    await nothing_is_held(rig)
    assert await update_state(rig) == UPDATE_IDLE
    await rig.hub.stop()


async def test_a_gateway_that_restarted_learns_of_the_update_from_the_hello(tmp_path: Path) -> None:
    """It was gone when the device accepted. To this gateway the update begins here."""
    rig = await rig_with_a_session(tmp_path)
    await restart(rig, update_timeout=0.5)
    parked = asyncio.create_task(send(rig, "s1"))
    await asyncio.sleep(SETTLE)
    assert not parked.done()

    begun = time.monotonic()
    back = await come_back(rig, updating=True)
    await parked
    await send(rig, "s2")
    assert await update_state(rig) == UPDATE_RUNNING
    assert announced(rig) == [UPDATE_RUNNING]
    assert work_for(back) == []

    # The device that says no more about it has 300 s from here.
    assert await next_work(back, 2) == ["s1", "s2"]
    assert time.monotonic() - begun >= 0.5
    await nothing_is_held(rig)
    assert await update_state(rig) == UPDATE_FAILED
    await rig.hub.stop()


async def test_a_gateway_that_restarted_holds_for_a_device_it_knows_to_be_updating(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path)
    await installing(rig)
    await restart(rig)
    # Held, and not parked with its socket.
    await asyncio.wait_for(send(rig, "s1"), timeout=SOON)

    back = await come_back(rig, client_build=BUILD)
    assert await next_work(back) == ["s1"]
    await nothing_is_held(rig)
    await rig.hub.stop()


async def test_the_link_of_a_device_that_updates_is_waited_for_as_long_as_the_first(
    tmp_path: Path,
) -> None:
    rig = await rig_with_a_session(tmp_path, offline_grace=0.1)
    await come_back(rig, updating=True)
    await rig.hub.detach_device(rig.device)
    await asyncio.sleep(0.4)
    assert rig.hub.device_online(rig.device_id) is True

    await come_back(rig)
    await rig.hub.detach_device(rig.device)
    await asyncio.sleep(0.4)
    assert rig.hub.device_online(rig.device_id) is False
    await rig.hub.stop()


async def test_the_gateway_asks_for_no_update_while_one_goes_on(tmp_path: Path) -> None:
    rig = await rig_with_a_session(tmp_path, update_quiet=0.05, served_build=lambda: BUILD)
    back = await come_back(rig, updating=True, client_build=OLD_BUILD)
    await asyncio.sleep(0.4)
    assert [item for item in frames_of(back) if item["type"] == "device.update"] == []

    back = await come_back(rig, client_build=OLD_BUILD)
    await asyncio.sleep(0.4)
    asks = [item for item in frames_of(back) if item["type"] == "device.update"]
    assert [ask["build"] for ask in asks] == [BUILD]
    await rig.hub.stop()


# ---- it ends ----


async def fail(rig: HubRig) -> None:
    await rig.hub.handle_device_frame(rig.device, {"type": "update.failed", "message": "no space"})


async def give_it_up(rig: HubRig) -> None:
    """A hello without the word: the client serves everything again."""
    await rig.hub.detach_device(rig.device)
    await come_back(rig, client_build=OLD_BUILD)


@pytest.mark.parametrize(("end", "state"), [(fail, UPDATE_FAILED), (give_it_up, UPDATE_IDLE)])
async def test_what_waits_goes_to_the_device_when_its_update_is_over(
    tmp_path: Path, end: Callable[[HubRig], Awaitable[None]], state: str
) -> None:
    rig = await rig_with_a_session(tmp_path)
    await away_to_update(rig)
    await send(rig, "s1")
    await come_back(rig, updating=True, client_build=OLD_BUILD)
    await asyncio.sleep(SETTLE)
    assert work_for(rig.device) == []

    await end(rig)
    assert await next_work(rig.device) == ["s1"]
    await nothing_is_held(rig)
    assert await update_state(rig) == state
    assert rig.device_id not in rig.hub._updates
    await rig.hub.stop()


# ---- it is not one ----


@pytest.mark.parametrize("word", [None, False, "yes", 1, {}])
async def test_only_a_true_says_that_the_device_updates(tmp_path: Path, word: object) -> None:
    rig = await rig_with_a_session(tmp_path)
    await installing(rig)
    back = await come_back(rig, updating=word)

    await send(rig, "s1")
    assert work_for(back) == ["s1"]
    assert await update_state(rig) == UPDATE_IDLE
    await nothing_is_held(rig)
    await rig.hub.stop()


# ---- over the sockets ----


def test_an_update_goes_on_over_the_sockets(client: TestClient, auth: dict[str, str]) -> None:
    enrolled = enroll_device(client, auth)
    device_id = enrolled["device_id"]
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    hello = device_hello(sessions=[session_summary(SESSION_ID, device_id)])
    message = {"type": "session.send", "session_id": SESSION_ID, "text": "hi"}
    stop = {"type": "session.stop", "session_id": SESSION_ID}

    def updated(app: Any) -> dict[str, Any]:
        row: dict[str, Any] = drain_until(app, "device.updated")["device"]
        return row

    with client.websocket_connect("/ws/app", headers=auth) as app:
        drain_until(app, "hello")
        with client.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json(hello)
            drain_until(device, "preferences")
            assert updated(app)["update_state"] == UPDATE_IDLE
            app.send_json(
                {"type": "device.update", "id": "u1", "device_id": device_id, "build": BUILD}
            )
            device.send_json(accepted(drain_until(device, "device.update")))
            assert updated(app)["update_state"] == UPDATE_RUNNING
            app.send_json({**message, "id": "s1"})
        with client.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json({**hello, "updating": True})
            drain_until(device, "preferences")
            row = updated(app)
            assert row["update_state"] == UPDATE_RUNNING
            # Between the device and the gateway. The apps know the state, which is enough.
            assert "updating" not in row
            app.send_json({**message, "id": "s2"})
            app.send_json({**stop, "id": "r1"})
            assert next_request(device)["id"] == "r1"
        with client.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json(hello)
            assert [next_request(device)["id"] for _ in range(2)] == ["s1", "s2"]
            assert updated(app)["update_state"] == UPDATE_IDLE
