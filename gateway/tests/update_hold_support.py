"""What the A86 tests share: a device that is asked to update, and the requests that wait."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from rc_gateway.connections import DeviceConnection
from rc_gateway.hub import GATEWAY_ORIGIN_ID, Hub, InternalReply

from .conftest import (
    HubRig,
    device_hello,
    fake_app,
    fake_device,
    frames_of,
    hub_rig,
    session_summary,
)

SESSION_ID = "eeee1111-2222-4333-8444-555555555555"
OTHER_SESSION_ID = "eeee2222-2222-4333-8444-555555555555"
REQUEST_ID = "99999999-2222-4333-8444-555555555555"
TERMINAL_ID = "77777777-2222-4333-8444-555555555555"
BUILD = "a" * 64
OLD_BUILD = "b" * 64
#: The requests that wait, as the protocol names them (§2.5). Those of the first line are sent on
#: when their time is over, and those of the second are refused.
SENT_ON = ("session.create", "session.send")
REFUSED = ("session.command", "session.takeover", "terminal.open")
STARTS_WORK = SENT_ON + REFUSED
#: Longer than any test runs: what is still waiting when a test looks was not let go by the clock.
LONG = 30.0
#: Long enough for a request that is not held to arrive, short enough to wait for in vain.
SETTLE = 0.15
#: How long a test waits for what has to come, which is far less than it would be held for.
SOON = 3.0


#: A hub that lets nothing go by the clock, unless a test gives one of its times.
PATIENT = dict.fromkeys(
    (
        "request_timeout",
        "update_timeout",
        "update_hold",
        "update_brief_hold",
        "offline_grace",
        "update_grace",
        "restart_grace",
    ),
    LONG,
)


async def rig_with_a_session(tmp_path: Path, **options: Any) -> HubRig:
    rig = await hub_rig(tmp_path, **{**PATIENT, **options})
    for session_id in (SESSION_ID, OTHER_SESSION_ID):
        summary = session_summary(session_id, rig.device_id)
        await rig.hub.handle_device_frame(
            rig.device, {"type": "session.updated", "session": summary}
        )
    frames_of(rig.app)
    return rig


async def restart(rig: HubRig, **options: Any) -> None:
    """The gateway after a clean restart: a new hub on the stores the first one left behind."""
    await rig.hub.stop()
    rig.hub = Hub(rig.index, rig.devices, **{**PATIENT, **options})
    rig.app = fake_app()
    await rig.hub.attach_app(rig.app)
    await rig.hub.start()


# ---- the update ----


def update_request(rig: HubRig) -> dict[str, Any]:
    return {"type": "device.update", "device_id": rig.device_id, "build": BUILD}


async def asked(rig: HubRig, by: str = "the gateway", *, timeout: float = LONG) -> dict[str, Any]:
    """Ask the device to update, and return the request as it received it."""
    if by == "an app":
        await rig.hub.handle_app_frame(rig.app, {**update_request(rig), "id": "u1"})
    else:
        asking = asyncio.create_task(
            rig.hub.ask_device(rig.device_id, update_request(rig), timeout)
        )
        # Kept by the rig's hub until it is answered; the task itself needs no one.
        asking.add_done_callback(lambda task: task.cancelled() or task.exception())
    (ask,) = await next_frames(rig.device, 1)
    assert ask["type"] == "device.update"
    return ask


async def installing(rig: HubRig, by: str = "the gateway") -> None:
    """The device has accepted an update, and installs it."""
    await rig.hub.handle_device_frame(rig.device, accepted(await asked(rig, by)))


async def come_back(rig: HubRig, **hello: Any) -> DeviceConnection:
    """The device says hello on a new link, which is brought in as ``ws/device_ws.py`` does."""
    back = fake_device(rig.device_id)
    await rig.hub.attach_device(back, updating=hello.get("updating") is True)
    sessions = [session_summary(SESSION_ID, rig.device_id)]
    assert await rig.hub.handle_device_hello(back, device_hello(**{"sessions": sessions, **hello}))
    rig.device = back
    return back


#: What a test does to the device for its requests to wait.
Wait = Callable[[HubRig], Awaitable[None]]


async def asked_to_update(rig: HubRig) -> None:
    await asked(rig)


async def away_to_update(rig: HubRig) -> None:
    await installing(rig)
    await rig.hub.detach_device(rig.device)


async def away_for_a_moment(rig: HubRig) -> None:
    """No update at all: the grace of a link that dropped (A13)."""
    await rig.hub.detach_device(rig.device)


HOWEVER_IT_WAITS = pytest.mark.parametrize(
    "wait", [asked_to_update, away_to_update, away_for_a_moment]
)


def accepted(ask: dict[str, Any]) -> dict[str, Any]:
    return {**done(ask["id"], ask["from"]), "result": {"accepted": True, "from": None}}


def refused(
    ask: dict[str, Any], *, code: str = "conflict", message: str = "1 session is running"
) -> dict[str, Any]:
    return {
        "type": "reply",
        "id": ask["id"],
        "from": ask["from"],
        "ok": False,
        "error": {"code": code, "message": message},
    }


def done(identifier: str, origin: str) -> dict[str, Any]:
    return {
        "type": "reply",
        "id": identifier,
        "from": origin,
        "ok": True,
        "result": {"accepted": "sent"},
    }


# ---- the requests ----


def request(rig: HubRig, kind: str, identifier: str, **fields: Any) -> dict[str, Any]:
    """A request of any kind, with every field one of them needs."""
    return {
        "type": kind,
        "id": identifier,
        "device_id": rig.device_id,
        "session_id": SESSION_ID,
        "request_id": REQUEST_ID,
        "terminal_id": TERMINAL_ID,
        "text": "hi",
        **fields,
    }


async def send(rig: HubRig, identifier: str, **fields: Any) -> None:
    await rig.hub.handle_app_frame(rig.app, request(rig, "session.send", identifier, **fields))


async def internal_send(rig: HubRig, text: str) -> InternalReply:
    """A message of the MCP connector, which has no socket."""
    return await rig.hub.request_as(
        "admin", {"type": "session.send", "session_id": SESSION_ID, "text": text}
    )


# ---- what came of them ----


def ids(connection: Any) -> list[str]:
    return [item["id"] for item in frames_of(connection)]


def work_for(connection: Any) -> list[str]:
    """What starts work among the frames queued for a device, past what the gateway asks itself."""
    return [item["id"] for item in frames_of(connection) if item["type"] in STARTS_WORK]


def replies(rig: HubRig) -> list[dict[str, Any]]:
    return [item for item in frames_of(rig.app) if item["type"] == "reply"]


async def next_frames(connection: Any, count: int) -> list[dict[str, Any]]:
    """The next ``count`` frames queued for a connection, however long a busy machine takes."""
    deadline = time.monotonic() + SOON
    seen: list[dict[str, Any]] = []
    while len(seen) < count:
        seen += frames_of(connection)
        assert time.monotonic() < deadline, f"saw {seen}"
        await asyncio.sleep(0.005)
    assert len(seen) == count, seen
    return seen


async def next_ids(connection: Any, count: int = 1) -> list[str]:
    return [item["id"] for item in await next_frames(connection, count)]


async def next_work(connection: Any, count: int = 1) -> list[str]:
    """As ``next_ids``, of a device that has said hello and is asked for its history as well."""
    deadline = time.monotonic() + SOON
    seen: list[str] = []
    while len(seen) < count:
        seen += work_for(connection)
        assert time.monotonic() < deadline, f"saw {seen}"
        await asyncio.sleep(0.005)
    return seen


async def next_refusal(rig: HubRig, identifier: str) -> tuple[str, str]:
    """The code and the message of the refusal the app gets for one of its requests."""
    (refusal,) = await next_refusals(rig, [identifier])
    return refusal


async def next_refusals(rig: HubRig, identifiers: list[str]) -> list[tuple[str, str]]:
    deadline = time.monotonic() + SOON
    errors: dict[str, tuple[str, str]] = {}
    while not errors.keys() >= set(identifiers):
        for item in replies(rig):
            if item["id"] in identifiers:
                assert item["ok"] is False, item
                errors[item["id"]] = (item["error"]["code"], item["error"]["message"])
        assert time.monotonic() < deadline, f"no answer to some of {identifiers}: {errors}"
        await asyncio.sleep(0.005)
    return [errors[identifier] for identifier in identifiers]


async def nothing_is_held(rig: HubRig) -> None:
    """Once whatever ended the hold has run its course, no trace of it is left."""
    deadline = time.monotonic() + SOON
    while rig.hub._holds._holds:
        assert time.monotonic() < deadline, "the device is still held"
        await asyncio.sleep(0.005)
    assert rig.hub._holds.keeps(rig.device_id) is False
    assert dict(rig.hub._holds._room._taken) == {}


def next_request(device: Any) -> dict[str, Any]:
    """The next frame on a device's socket that an app asked for, past what the gateway asks."""
    while True:
        frame: dict[str, Any] = device.receive_json()
        if frame.get("from") not in (None, GATEWAY_ORIGIN_ID):
            return frame
