"""Amendment A36: the gateway brings every device to the wheel it serves, without being asked."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway.auto_update import (
    UPDATE_PATIENCE_SECONDS,
    UPDATE_SOON_SECONDS,
    UpdatePace,
    is_busy,
)
from rc_gateway.connections import Connection
from rc_gateway.devices import UPDATE_FAILED, UPDATE_IDLE, UPDATE_RUNNING
from rc_gateway.frames import REQUEST_TIMEOUT_SECONDS
from rc_gateway.hub import UPDATE_TIMEOUT_MESSAGE
from rc_gateway.state import GatewayState

from .conftest import (
    SHORT_QUIET_SECONDS,
    HubRig,
    device_hello,
    drain_until,
    enroll_device,
    fake_device,
    frames_of,
    hub_rig,
    session_summary,
    write_wheel,
)

SERVED_BUILD = "a" * 64
OLD_BUILD = "b" * 64
NEXT_BUILD = "c" * 64
SESSION_ID = "dddd1111-2222-4333-8444-555555555555"

#: Long enough for the store reads the policy makes on its way to the device, short enough that a
#: test asserting nothing was asked does not sit around.
SETTLE_SECONDS = 0.3


class Served:
    """The build the gateway serves, which a test can change as a deployment would."""

    def __init__(self, build: str | None) -> None:
        self.build = build

    def __call__(self) -> str | None:
        return self.build


async def rig_with_wheel(
    tmp_path: Path,
    *,
    build: str | None = SERVED_BUILD,
    update_retry: float = 30.0,
    update_timeout: float = 30.0,
    update_quiet: float = SHORT_QUIET_SECONDS,
    update_soon: float = UPDATE_SOON_SECONDS,
    update_patience: float = UPDATE_PATIENCE_SECONDS,
    request_timeout: float = REQUEST_TIMEOUT_SECONDS,
) -> tuple[HubRig, Served]:
    served = Served(build)
    rig = await hub_rig(
        tmp_path,
        request_timeout=request_timeout,
        update_timeout=update_timeout,
        update_retry=update_retry,
        update_quiet=update_quiet,
        update_soon=update_soon,
        update_patience=update_patience,
        served_build=served,
    )
    return rig, served


@pytest.mark.asyncio
async def test_a_device_behind_the_served_wheel_is_asked_on_its_own(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))

    ask = await next_ask(rig.device)
    assert ask is not None
    assert ask["build"] == SERVED_BUILD
    assert ask["from"] == "gateway"
    assert ask["device_id"] == rig.device_id
    assert ask["notify"] is True
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_an_accepted_automatic_update_shows_as_updating(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None
    frames_of(rig.app)

    await rig.hub.handle_device_frame(rig.device, accepted(ask))
    announced = await next_frame(rig.app, "device.updated")
    assert announced is not None
    assert announced["device"]["update_state"] == UPDATE_RUNNING
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_quiet_device_is_asked_only_after_the_quiet_period(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=0.4)
    started = time.monotonic()
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))

    assert await next_ask(rig.device, timeout=0.2) is None
    ask = await next_ask(rig.device)
    assert ask is not None
    assert time.monotonic() - started >= 0.4
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_with_a_turn_in_progress_is_not_asked_until_it_has_been_quiet(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=0.3)
    await rig.hub.handle_device_hello(
        rig.device, device_hello(client_build=OLD_BUILD, sessions=[running_session(rig.device_id)])
    )
    assert await next_ask(rig.device, timeout=0.6) is None

    quiet_from = time.monotonic()
    await rig.hub.handle_device_frame(
        rig.device,
        {"type": "session.updated", "session": session_summary(SESSION_ID, rig.device_id)},
    )
    ask = await next_ask(rig.device)
    assert ask is not None and ask["build"] == SERVED_BUILD
    assert time.monotonic() - quiet_from >= 0.3
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_the_quiet_clock_starts_over_when_a_session_turns_busy(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=1.0)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    await asyncio.sleep(0.3)
    await rig.hub.handle_device_frame(
        rig.device, {"type": "session.updated", "session": running_session(rig.device_id)}
    )
    await asyncio.sleep(0.1)
    quiet_from = time.monotonic()
    await rig.hub.handle_device_frame(
        rig.device,
        {"type": "session.updated", "session": session_summary(SESSION_ID, rig.device_id)},
    )

    ask = await next_ask(rig.device, timeout=3.0)

    assert ask is not None
    assert time.monotonic() - quiet_from >= 1.0
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_busy_session_that_is_removed_leaves_the_device_quiet(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=0.1)
    await rig.hub.handle_device_hello(
        rig.device, device_hello(client_build=OLD_BUILD, sessions=[running_session(rig.device_id)])
    )
    assert await next_ask(rig.device, timeout=0.3) is None

    await rig.hub.handle_device_frame(
        rig.device, {"type": "session.removed", "session_id": SESSION_ID}
    )

    assert await next_ask(rig.device) is not None
    await rig.hub.stop()


@pytest.mark.parametrize(
    ("summary", "busy"),
    [
        ({"control": "remote", "state": "running"}, True),
        ({"control": "shared", "state": "running"}, True),
        ({"control": "remote", "state": "starting"}, True),
        ({"control": "shared", "state": "needs_approval"}, True),
        ({"control": "remote", "state": "needs_input"}, True),
        ({"control": "terminal", "state": "running"}, False),
        ({"control": "none", "state": "running"}, False),
        ({"control": "remote", "state": "idle"}, False),
        ({"control": "remote", "state": "readonly"}, False),
        ({"control": "remote", "state": "idle", "queued": 1}, True),
        ({"control": "shared", "state": "idle", "queued": 2}, True),
        ({"control": "terminal", "state": "readonly", "queued": 2}, False),
        ({"control": "none", "state": "idle", "queued": 1}, False),
        ({"control": "remote", "state": "idle", "queued": 0}, False),
        ({"control": "remote", "state": "idle", "queued": True}, False),
        ({"state": "running"}, False),
    ],
)
def test_what_keeps_a_device_from_being_updated(summary: dict[str, Any], busy: bool) -> None:
    assert is_busy(summary) is busy


@pytest.mark.asyncio
async def test_a_device_that_is_never_quiet_is_asked_anyway_after_the_patience(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=0.1, update_patience=0.4)
    started = time.monotonic()
    await rig.hub.handle_device_frame(
        rig.device, {"type": "session.updated", "session": running_session(rig.device_id)}
    )
    await rig.hub.handle_device_hello(
        rig.device, device_hello(client_build=OLD_BUILD, sessions=[running_session(rig.device_id)])
    )

    assert await next_ask(rig.device, timeout=0.25) is None
    ask = await next_ask(rig.device)

    assert ask is not None and ask["build"] == SERVED_BUILD
    assert time.monotonic() - started >= 0.4
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_that_refuses_is_asked_again_once_quiet_and_not_sooner_than_the_retry(
    tmp_path: Path,
) -> None:
    """`conflict` is the device's own rule, wider than the gateway's: it may refuse a quiet one."""
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=0.05, update_retry=0.5)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None

    refused_at = time.monotonic()
    await rig.hub.handle_device_frame(rig.device, refused(ask, "a terminal is attached"))
    assert await next_ask(rig.device, timeout=0.3) is None
    again = await next_ask(rig.device)

    assert again is not None and again["build"] == SERVED_BUILD
    assert time.monotonic() - refused_at >= 0.5
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_that_refused_is_not_asked_again_while_a_session_is_running(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=0.05, update_retry=0.05)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None
    # The session is known before the refusal: after it, a slow machine would let `update_retry`
    # pass and be asked again while no session runs yet.
    await rig.hub.handle_device_frame(
        rig.device, {"type": "session.updated", "session": running_session(rig.device_id)}
    )
    await rig.hub.handle_device_frame(rig.device, refused(ask, "1 session is running"))

    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None

    await rig.hub.handle_device_frame(
        rig.device,
        {"type": "session.updated", "session": session_summary(SESSION_ID, rig.device_id)},
    )
    assert await next_ask(rig.device) is not None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_wheel_deployed_while_a_device_was_busy_is_the_one_asked_for(
    tmp_path: Path,
) -> None:
    rig, served = await rig_with_wheel(tmp_path, update_quiet=0.05, update_retry=0.05)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None and ask["build"] == SERVED_BUILD

    await rig.hub.handle_device_frame(rig.device, refused(ask, "1 session is running"))
    served.build = NEXT_BUILD
    again = await next_ask(rig.device)
    assert again is not None and again["build"] == NEXT_BUILD
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_client_that_cannot_update_itself_is_asked_once(tmp_path: Path) -> None:
    """A client installed from source answers `unsupported`, and is left alone (A36)."""
    rig, _ = await rig_with_wheel(tmp_path, update_retry=0.05)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None

    await rig.hub.handle_device_frame(
        rig.device, refused(ask, "installed from source", code="unsupported")
    )
    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    # Not even another hello on the same connection asks again.
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    await rig.hub.stop()


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("conflict", "already on this build"),
        ("agent_unavailable", "this device is updating; try again in a moment"),
        ("internal", "something went wrong"),
    ],
)
@pytest.mark.asyncio
async def test_whatever_a_device_refuses_with_it_is_asked_again_after_the_retry_period(
    tmp_path: Path, code: str, message: str
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_retry=0.5)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None

    refused_at = time.monotonic()
    await rig.hub.handle_device_frame(rig.device, refused(ask, message, code=code))
    assert await next_ask(rig.device) is not None
    assert time.monotonic() - refused_at >= 0.5
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_that_did_not_answer_is_asked_again_after_the_retry_period(
    tmp_path: Path,
) -> None:
    """A computer that was too busy to answer once is not left alone until its link drops."""
    rig, _ = await rig_with_wheel(tmp_path, request_timeout=0.2, update_retry=0.5)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    assert await next_ask(rig.device) is not None

    asked_at = time.monotonic()
    again = await next_ask(rig.device)
    assert again is not None and again["build"] == SERVED_BUILD
    # The retry period begins when the gateway gives the answer up.
    assert time.monotonic() - asked_at >= 0.6
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_failed_update_is_remembered_and_never_retried_by_the_gateway(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path)
    await drive_failure(rig, "the wheel's SHA-256 did not match")
    record = await rig.devices.get(rig.device_id)
    assert record is not None
    assert record.update_state == UPDATE_FAILED
    assert record.update_failed_build == SERVED_BUILD

    # The old client comes back: the failure is what a person has to see, so it survives the
    # hello that A22 used to clear, and nothing is asked again.
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    restored = await rig.devices.get(rig.device_id)
    assert restored is not None
    assert restored.update_state == UPDATE_FAILED
    assert restored.update_message == "the wheel's SHA-256 did not match"
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_that_moved_to_another_build_takes_the_failure_with_it(
    tmp_path: Path,
) -> None:
    """Somebody re-ran the installer: the machine is not where it failed, so nothing says it is."""
    rig, _ = await rig_with_wheel(tmp_path)
    await drive_failure(rig, "uv is not installed")

    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=NEXT_BUILD))
    record = await rig.devices.get(rig.device_id)
    assert record is not None
    assert record.update_state == UPDATE_IDLE
    assert record.update_message is None
    assert record.update_failed_build is None
    assert record.client_build == NEXT_BUILD
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_that_never_comes_back_remembers_the_build_it_failed_on(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_timeout=0.05)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None
    await rig.hub.handle_device_frame(rig.device, accepted(ask))

    assert await wait_for_state(rig, UPDATE_FAILED) == UPDATE_FAILED
    record = await rig.devices.get(rig.device_id)
    assert record is not None
    assert record.update_message == UPDATE_TIMEOUT_MESSAGE
    assert record.update_failed_build == SERVED_BUILD
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_an_app_retry_is_forwarded_and_clears_the_memory(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path)
    await drive_failure(rig, "uv is not installed")
    frames_of(rig.device)

    await rig.hub.handle_app_frame(
        rig.app,
        {
            "type": "device.update",
            "id": "retry-1",
            "device_id": rig.device_id,
            "build": SERVED_BUILD,
        },
    )
    forwarded = await next_ask(rig.device)
    assert forwarded is not None
    assert forwarded["from"] == rig.app.id
    assert forwarded["id"] == "retry-1"

    await rig.hub.handle_device_frame(rig.device, accepted(forwarded))
    record = await rig.devices.get(rig.device_id)
    assert record is not None
    assert record.update_state == UPDATE_RUNNING
    assert record.update_failed_build is None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_newer_wheel_is_asked_for_although_the_last_one_failed(tmp_path: Path) -> None:
    rig, served = await rig_with_wheel(tmp_path)
    await drive_failure(rig, "the installer exited 1")

    served.build = NEXT_BUILD
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None and ask["build"] == NEXT_BUILD
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_client_with_no_build_of_its_own_is_asked_nothing(tmp_path: Path) -> None:
    """`client_build` is null on a client installed from source: there is nothing to compare."""
    rig, _ = await rig_with_wheel(tmp_path)
    await rig.hub.handle_device_hello(rig.device, device_hello())
    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_gateway_with_no_wheel_asks_nothing(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path, build=None)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_already_on_the_served_build_is_asked_nothing(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=SERVED_BUILD))
    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_an_update_that_works_leaves_the_row_idle(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None
    await rig.hub.handle_device_frame(rig.device, accepted(ask))

    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=SERVED_BUILD))
    record = await rig.devices.get(rig.device_id)
    assert record is not None
    assert record.update_state == UPDATE_IDLE
    assert record.client_build == SERVED_BUILD
    assert record.update_failed_build is None
    await rig.hub.stop()


def test_the_automatic_update_runs_over_the_sockets(
    tmp_path: Path, client: TestClient, auth: dict[str, str]
) -> None:
    """Nobody presses anything: the device says hello, and the gateway asks for the wheel."""
    build = write_wheel(tmp_path, version="1.4.6", body=b"the newest wheel")
    enrolled = enroll_device(client, auth)
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    with client.websocket_connect("/ws/app", headers=auth) as app:
        drain_until(app, "hello")
        with client.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json(device_hello(client_build=OLD_BUILD))
            asked = drain_until(device, "device.update")
            assert asked["build"] == build
            assert asked["from"] == "gateway"
            device.send_json(
                {
                    "type": "reply",
                    "id": asked["id"],
                    "from": asked["from"],
                    "ok": True,
                    "result": {"accepted": True, "from": OLD_BUILD},
                }
            )
            updated = drain_until_update(app, UPDATE_RUNNING)
    assert updated["update_state"] == UPDATE_RUNNING


# ---- a computer that always works (A86) ----


@pytest.mark.asyncio
async def test_a_busy_client_that_tells_is_asked_after_ten_minutes_whatever_it_is_doing(
    tmp_path: Path,
) -> None:
    """Only it knows what its restart would cut short, so the gateway no longer waits for quiet."""
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=0.1, update_soon=0.5)
    started = time.monotonic()
    await rig.hub.handle_device_hello(rig.device, busy_hello(rig, update_notify=True))

    ask = await next_ask(rig.device)

    assert ask is not None and ask["build"] == SERVED_BUILD
    assert ask["notify"] is True
    assert time.monotonic() - started >= 0.5
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_busy_client_that_tells_is_asked_again_after_the_retry_period(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_soon=0.05, update_retry=0.5)
    await rig.hub.handle_device_hello(rig.device, busy_hello(rig, update_notify=True))
    ask = await next_ask(rig.device)
    assert ask is not None

    refused_at = time.monotonic()
    await rig.hub.handle_device_frame(rig.device, refused(ask, "1 session is running"))
    again = await next_ask(rig.device)

    assert again is not None and again["build"] == SERVED_BUILD
    assert time.monotonic() - refused_at >= 0.5
    await rig.hub.stop()


@pytest.mark.parametrize("flag", [None, False, "yes"])
@pytest.mark.asyncio
async def test_a_busy_older_client_is_asked_at_its_first_free_instant_and_not_before(
    tmp_path: Path, flag: object
) -> None:
    """It refuses while a session works, and the pause between two turns is all it offers."""
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=30.0, update_soon=0.2)
    await rig.hub.handle_device_hello(rig.device, busy_hello(rig, update_notify=flag))
    assert await next_ask(rig.device, timeout=0.5) is None

    await change_session(rig, state="idle")
    # The next turn begins right behind the last one: one instant has to be enough.
    await change_session(rig, state="running")
    ask = await next_ask(rig.device)

    assert ask is not None and ask["build"] == SERVED_BUILD
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_an_older_client_that_falls_free_early_is_asked_when_the_ten_minutes_are_over(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=30.0, update_soon=0.6)
    started = time.monotonic()
    await rig.hub.handle_device_hello(rig.device, busy_hello(rig))
    await asyncio.sleep(0.1)
    await change_session(rig, state="idle")

    assert await next_ask(rig.device) is not None
    assert time.monotonic() - started >= 0.6
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_an_older_client_that_refused_is_asked_at_its_first_free_instant_after_the_retry(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=30.0, update_soon=0.05, update_retry=1.0)
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None
    refused_at = time.monotonic()
    await change_session(rig, state="running")
    await rig.hub.handle_device_frame(rig.device, refused(ask, "1 session is running"))

    # A free instant inside the retry period is not one to ask in.
    await change_session(rig, state="idle")
    await change_session(rig, state="running")
    assert await next_ask(rig.device, timeout=1.2) is None

    await change_session(rig, state="idle")
    await change_session(rig, state="running")
    assert await next_ask(rig.device) is not None
    assert time.monotonic() - refused_at >= 1.0
    await rig.hub.stop()


# ---- `update.ready` (A86) ----


@pytest.mark.parametrize("build", [SERVED_BUILD, NEXT_BUILD])
@pytest.mark.asyncio
async def test_a_device_that_says_it_is_free_is_asked_at_once(tmp_path: Path, build: str) -> None:
    """In spite of the retry period and the quiet clock, and whatever build it names."""
    rig, _ = await rig_with_wheel(tmp_path, update_quiet=30.0, update_soon=0.05, update_retry=30.0)
    await rig.hub.handle_device_hello(rig.device, busy_hello(rig, update_notify=True))
    ask = await next_ask(rig.device)
    assert ask is not None
    await rig.hub.handle_device_frame(rig.device, refused(ask, "1 session is running"))
    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None

    await rig.hub.handle_device_frame(rig.device, {"type": "update.ready", "build": build})
    again = await next_ask(rig.device)

    assert again is not None
    assert again["build"] == SERVED_BUILD
    assert again["notify"] is True
    assert again["id"] != ask["id"]
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_that_is_free_right_behind_its_refusal_is_asked_at_once(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_soon=0.05, update_retry=30.0)
    await rig.hub.handle_device_hello(rig.device, busy_hello(rig, update_notify=True))
    ask = await next_ask(rig.device)
    assert ask is not None

    await rig.hub.handle_device_frame(rig.device, refused(ask, "1 session is running"))
    await rig.hub.handle_device_frame(rig.device, {"type": "update.ready", "build": SERVED_BUILD})

    assert await next_ask(rig.device) is not None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_one_notice_earns_one_request(tmp_path: Path) -> None:
    """A device that is in use again when the request arrives says so, and is left alone."""
    rig, _ = await rig_with_wheel(tmp_path, update_soon=0.05, update_retry=30.0)
    await rig.hub.handle_device_hello(rig.device, busy_hello(rig, update_notify=True))
    ask = await next_ask(rig.device)
    assert ask is not None
    await rig.hub.handle_device_frame(rig.device, refused(ask, "1 session is running"))
    await rig.hub.handle_device_frame(rig.device, {"type": "update.ready", "build": SERVED_BUILD})
    again = await next_ask(rig.device)
    assert again is not None

    await rig.hub.handle_device_frame(rig.device, refused(again, "1 session is running"))
    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_that_did_not_answer_and_says_it_is_free_is_asked_at_once(
    tmp_path: Path,
) -> None:
    rig, _ = await rig_with_wheel(tmp_path, request_timeout=0.2, update_retry=30.0)
    hello = device_hello(client_build=OLD_BUILD, update_notify=True)
    await rig.hub.handle_device_hello(rig.device, hello)
    assert await next_ask(rig.device) is not None
    assert await next_ask(rig.device, timeout=0.5) is None

    await rig.hub.handle_device_frame(rig.device, {"type": "update.ready", "build": SERVED_BUILD})
    assert await next_ask(rig.device) is not None
    await rig.hub.stop()


async def runs_the_served_build(rig: HubRig) -> None:
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=SERVED_BUILD))


async def cannot_update_itself(rig: HubRig) -> None:
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None
    await rig.hub.handle_device_frame(
        rig.device, refused(ask, "installed from source", code="unsupported")
    )


async def failed_on_the_build(rig: HubRig) -> None:
    await drive_failure(rig, "uv is not installed")


async def is_updating(rig: HubRig) -> None:
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None
    await rig.hub.handle_device_frame(rig.device, accepted(ask))


async def said_no_hello(rig: HubRig) -> None:
    """Nothing is known of its build."""


@pytest.mark.parametrize(
    "state",
    [
        runs_the_served_build,
        cannot_update_itself,
        failed_on_the_build,
        is_updating,
        said_no_hello,
    ],
)
@pytest.mark.asyncio
async def test_a_notice_nobody_waits_for_is_ignored(
    tmp_path: Path, state: Callable[[HubRig], Awaitable[None]]
) -> None:
    rig, _ = await rig_with_wheel(tmp_path)
    await state(rig)

    await rig.hub.handle_device_frame(rig.device, {"type": "update.ready", "build": SERVED_BUILD})

    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_device_that_failed_meanwhile_is_not_asked_although_it_says_it_is_free(
    tmp_path: Path,
) -> None:
    """The usual checks come first: a person's Retry failed on this build while it waited."""
    rig, _ = await rig_with_wheel(tmp_path, update_soon=0.05, update_retry=30.0)
    await rig.hub.handle_device_hello(rig.device, busy_hello(rig, update_notify=True))
    ask = await next_ask(rig.device)
    assert ask is not None
    await rig.hub.handle_device_frame(rig.device, refused(ask, "1 session is running"))
    await rig.devices.set_update(
        rig.device_id, UPDATE_FAILED, "no space left", failed_build=SERVED_BUILD
    )

    await rig.hub.handle_device_frame(rig.device, {"type": "update.ready", "build": SERVED_BUILD})

    assert await next_ask(rig.device, timeout=SETTLE_SECONDS) is None
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_notice_from_a_replaced_connection_is_ignored(tmp_path: Path) -> None:
    rig, _ = await rig_with_wheel(tmp_path, update_soon=0.05, update_retry=30.0)
    older = rig.device
    newer = fake_device(rig.device_id)
    await rig.hub.attach_device(newer)
    await rig.hub.handle_device_hello(newer, busy_hello(rig, update_notify=True))
    ask = await next_ask(newer)
    assert ask is not None
    await rig.hub.handle_device_frame(newer, refused(ask, "1 session is running"))

    await rig.hub.handle_device_frame(older, {"type": "update.ready", "build": SERVED_BUILD})
    assert await next_ask(newer, timeout=SETTLE_SECONDS) is None

    await rig.hub.handle_device_frame(newer, {"type": "update.ready", "build": SERVED_BUILD})
    assert await next_ask(newer) is not None
    await rig.hub.stop()


def test_a_busy_device_is_asked_again_when_it_is_free_over_the_sockets(
    tmp_path: Path, client: TestClient, auth: dict[str, str], state: GatewayState
) -> None:
    build = write_wheel(tmp_path, version="1.4.6", body=b"the newest wheel")
    enrolled = enroll_device(client, auth)
    device_id = enrolled["device_id"]
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    hello = device_hello(
        client_build=OLD_BUILD, update_notify=True, sessions=[running_session(device_id)]
    )
    state.hub._auto_update._pace = UpdatePace(soon=0.05)
    with client.websocket_connect("/ws/device", headers=headers) as device:
        device.send_json(hello)
        asked = drain_until(device, "device.update")
        assert asked["notify"] is True
        device.send_json(refused(asked, "1 session is running"))
        device.send_json({"type": "update.ready", "build": build})
        again = drain_until(device, "device.update")
    assert again["build"] == build
    assert again["id"] != asked["id"]


def busy_hello(rig: HubRig, **overrides: Any) -> dict[str, Any]:
    """The hello of a device that is behind and works. An ``update_notify`` of None is left out."""
    if overrides.get("update_notify") is None:
        overrides.pop("update_notify", None)
    sessions = [running_session(rig.device_id)]
    return device_hello(client_build=OLD_BUILD, sessions=sessions, **overrides)


async def change_session(rig: HubRig, *, state: str) -> None:
    summary = session_summary(SESSION_ID, rig.device_id, state=state)
    await rig.hub.handle_device_frame(rig.device, {"type": "session.updated", "session": summary})


async def drive_failure(rig: HubRig, message: str) -> None:
    """Take one device through an automatic update that the device reports as failed."""
    await rig.hub.handle_device_hello(rig.device, device_hello(client_build=OLD_BUILD))
    ask = await next_ask(rig.device)
    assert ask is not None
    await rig.hub.handle_device_frame(rig.device, accepted(ask))
    assert await wait_for_state(rig, UPDATE_RUNNING) == UPDATE_RUNNING
    await rig.hub.handle_device_frame(rig.device, {"type": "update.failed", "message": message})


async def next_ask(connection: Connection, *, timeout: float = 2.0) -> dict[str, Any] | None:
    """The next ``device.update`` queued for a device, or None if none arrives in time."""
    return await next_frame(connection, "device.update", timeout=timeout)


async def next_frame(
    connection: Connection, kind: str, *, timeout: float = 2.0
) -> dict[str, Any] | None:
    """The next frame of ``kind`` queued for a connection, or None if none arrives in time.

    The policy runs as its own task and reads the device row across a thread before it asks, so a
    test cannot assume anything is queued by the time the call it made has returned.
    """
    deadline = time.monotonic() + timeout
    while True:
        for frame in frames_of(connection):
            if frame.get("type") == kind:
                return frame
        if time.monotonic() >= deadline:
            return None
        await asyncio.sleep(0.01)


async def wait_for_state(rig: HubRig, state: str, *, timeout: float = 2.0) -> str:
    """Poll the stored device row until it reaches ``state``, and report what it is either way."""
    deadline = time.monotonic() + timeout
    while True:
        record = await rig.devices.get(rig.device_id)
        current = "" if record is None else record.update_state
        if current == state or time.monotonic() >= deadline:
            return current
        await asyncio.sleep(0.01)


def accepted(ask: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "reply",
        "id": ask["id"],
        "from": ask["from"],
        "ok": True,
        "result": {"accepted": True, "from": OLD_BUILD},
    }


def refused(ask: dict[str, Any], message: str, *, code: str = "conflict") -> dict[str, Any]:
    return {
        "type": "reply",
        "id": ask["id"],
        "from": ask["from"],
        "ok": False,
        "error": {"code": code, "message": message},
    }


def running_session(device_id: str) -> dict[str, Any]:
    return session_summary(SESSION_ID, device_id, state="running")


def drain_until_update(app: Any, state: str, limit: int = 40) -> dict[str, Any]:
    """Read app frames until a device is announced in ``state``.

    The device coming online is announced first and says nothing about an update, so a plain
    "the next `device.updated`" would read the wrong frame.
    """
    seen: list[str] = []
    for _ in range(limit):
        frame = app.receive_json()
        seen.append(str(frame.get("type")))
        if frame.get("type") == "device.updated" and frame["device"]["update_state"] == state:
            device: dict[str, Any] = frame["device"]
            return device
    raise AssertionError(f"no device reached {state!r}; saw {seen}")
