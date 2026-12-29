"""The line through the whole gateway (A73): where an app finds it, and where nobody ever does."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rc_gateway.activity.feed import SETTLE_SECONDS
from rc_gateway.hub import Hub, SessionTransition
from rc_gateway.state import GatewayState

from ..catch_up_support import subscribe, until
from ..conftest import (
    add_member,
    another_device,
    device_hello,
    drain_until,
    enroll_device,
    fake_app,
    frames_of,
    hub_rig,
    session_summary,
)
from ..test_schema import check
from .events import Event, Timeline
from .support import SAID, SESSION, hello, play, publish, settled, told

OTHER = "ac740000-2222-4333-8444-555555555555"
FORGED = {"kind": "reply", "text": "forged", "at": 1}


def done(say: Timeline, text: str = SAID) -> list[Event]:
    return [say.started(), say.said(text), say.completed()]


# ---- where an app finds it ----


@pytest.mark.asyncio
async def test_every_app_of_the_account_is_told_and_updated_at_stays(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    second = fake_app()
    await rig.hub.attach_app(second)
    await publish(rig, state="running", updated_at=7)
    frames_of(rig.app), frames_of(second)
    say = Timeline()

    await play(rig, *done(say))
    await settled()

    line = {"kind": "reply", "text": SAID, "at": say.now}
    small = {
        "type": "session.activity",
        "device_id": rig.device_id,
        "session_id": SESSION,
        "activity": line,
    }
    # Neither app is subscribed: the list shows the line of a session nobody has open.
    assert frames_of(rig.app) == [small]
    assert frames_of(second) == [small]
    listed = (await hello(rig))["sessions"]
    assert [(item["activity"], item["updated_at"]) for item in listed] == [(line, 7)]
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_summary_and_a_subscribe_carry_the_line(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    say = Timeline()
    await publish(rig, state="running")
    await play(rig, *done(say))
    await settled()
    frames_of(rig.app)

    await publish(rig, title="A new title", last_seq=say.seq)
    await subscribe(rig, since=say.seq, session_id=SESSION)

    (updated, reply) = frames_of(rig.app)
    assert updated["session"]["title"] == "A new title"
    assert updated["session"]["activity"]["text"] == SAID
    assert reply["result"]["session"]["activity"] == updated["session"]["activity"]
    await rig.hub.stop()


def test_the_listing_the_hello_and_the_frames_match_the_schema(
    client: TestClient, auth: dict[str, str]
) -> None:
    enrolled = enroll_device(client, auth)
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    summary = session_summary(SESSION, enrolled["device_id"])
    say = Timeline()
    with (
        client.websocket_connect("/ws/app", headers=auth) as app,
        client.websocket_connect("/ws/device", headers=headers) as device,
    ):
        drain_until(app, "hello")
        device.send_json(device_hello(sessions=[summary]))
        device.receive_json()
        for event in (
            say.started(),
            say.approval("0f8fad5b-d9cb-469f-a165-70867728950e", "uv sync", reason="Install it."),
        ):
            device.send_json({"type": "session.event", "session_id": SESSION, "event": event})
        asked = drain_until(app, "session.activity")
        check(asked, "app_frames.json", "SessionActivity")
        assert asked["activity"]["text"] == "Install it."
        device.send_json({"type": "session.updated", "session": {**summary, "title": "New"}})
        updated = drain_until(app, "session.updated")
        check(updated, "app_frames.json", "SessionUpdated")
        assert updated["session"]["activity"] == asked["activity"]
        listed = client.get("/api/sessions", headers=auth).json()
        check(listed, "http.json", "SessionListResponse")
        assert listed["sessions"][0]["activity"] == asked["activity"]
        with client.websocket_connect("/ws/app", headers=auth) as late:
            greeting = drain_until(late, "hello")
            check(greeting, "app_frames.json", "Hello")
            assert greeting["sessions"][0]["activity"] == asked["activity"]


@pytest.mark.asyncio
async def test_a_command_goes_out_as_the_agent_described_it(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    say = Timeline()
    await publish(rig, state="running")
    command = "uv run pytest tests/auth -q"
    wrote = {"command": command, "description": "Run the auth tests"}
    await play(rig, say.started(), say.tool("call", command, input=wrote))
    await asyncio.sleep(SETTLE_SECONDS * 1.5)

    sent = frames_of(rig.app)
    assert command not in str(sent[-1])
    check(sent[-1], "app_frames.json", "SessionActivity")
    assert sent[-1]["activity"] == {
        "kind": "step",
        "tool_kind": "shell",
        "text": "Run the auth tests",
        "described": True,
        "at": say.now,
    }
    await rig.hub.stop()


# ---- nobody else's ----


@pytest.mark.asyncio
async def test_another_account_is_sent_nothing_and_finds_nothing(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    stranger = fake_app("eve")
    await rig.hub.attach_app(stranger)
    await another_device(rig, account="eve")
    say = Timeline()
    await publish(rig, state="running")
    await play(rig, *done(say))
    await asyncio.sleep(SETTLE_SECONDS * 1.5)

    assert SAID in str(frames_of(rig.app))
    assert frames_of(stranger) == []
    assert (await hello(rig, "eve"))["sessions"] == []
    await subscribe(rig, stranger, since=0, session_id=SESSION)
    await rig.hub.handle_app_frame(
        stranger, {"type": "session.seen", "id": "s2", "session_id": SESSION}
    )
    await settled()
    refused = frames_of(stranger)
    assert [frame["ok"] for frame in refused] == [False, False]
    assert SAID not in str(refused)
    await rig.hub.stop()


def test_another_accounts_listing_has_no_line(client: TestClient, auth: dict[str, str]) -> None:
    enrolled = enroll_device(client, auth)
    member = add_member(client, auth, "eve")
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    with (
        client.websocket_connect("/ws/app", headers=auth) as app,
        client.websocket_connect("/ws/device", headers=headers) as device,
    ):
        drain_until(app, "hello")
        device.send_json(device_hello(sessions=[session_summary(SESSION, enrolled["device_id"])]))
        device.receive_json()
        for event in done(Timeline()):
            device.send_json({"type": "session.event", "session_id": SESSION, "event": event})
        drain_until(app, "session.activity")
        assert SAID in client.get("/api/sessions", headers=auth).text
        theirs = client.get("/api/sessions", headers=member)
        assert theirs.json()["sessions"] == []
        assert SAID not in theirs.text


@pytest.mark.asyncio
async def test_a_device_cannot_write_a_line_into_another_devices_session(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    say = Timeline()
    await publish(rig, state="running")
    await play(rig, *done(say))
    await settled()
    frames_of(rig.app)

    for account in ("admin", "eve"):
        intruder = await another_device(rig, account=account)
        await rig.hub.handle_device_frame(
            intruder,
            {
                "type": "session.event",
                "session_id": SESSION,
                "event": say.said("INJECTED", block_id="x"),
            },
        )
        await rig.hub.handle_device_frame(
            intruder,
            {
                "type": "session.updated",
                "session": session_summary(SESSION, intruder.device_id, archived=True),
            },
        )
    await settled()

    assert frames_of(rig.app) == []
    assert (await hello(rig))["sessions"][0]["activity"]["text"] == SAID
    await rig.hub.stop()


# ---- what a device says under that name ----


@pytest.mark.asyncio
async def test_what_a_device_sends_under_the_name_reaches_no_app_and_no_disk(
    tmp_path: Path,
) -> None:
    rig = await hub_rig(tmp_path)
    forged = session_summary(SESSION, rig.device_id, activity=FORGED)
    await rig.hub.handle_device_hello(rig.device, device_hello(sessions=[forged]))
    await rig.hub.handle_device_frame(rig.device, {"type": "session.updated", "session": forged})
    await rig.hub.handle_app_frame(
        rig.app,
        {
            "type": "session.set",
            "id": "s1",
            "device_id": rig.device_id,
            "session_id": SESSION,
            "title": "New",
        },
    )
    request = next(item for item in frames_of(rig.device) if item["type"] == "session.set")
    await rig.hub.handle_device_frame(
        rig.device,
        {
            "type": "reply",
            "id": "s1",
            "from": request["from"],
            "ok": True,
            "result": {"session": forged},
        },
    )
    await settled()

    sent = frames_of(rig.app)
    assert [frame["ok"] for frame in sent if frame["type"] == "reply"] == [True]
    assert "forged" not in str(sent)
    assert "activity" not in (await hello(rig))["sessions"][0]
    indexed = await rig.index.get(SESSION)
    assert indexed is not None
    assert "activity" not in indexed.summary
    await rig.hub.stop()


# ---- memory only ----


@pytest.mark.asyncio
async def test_the_line_is_never_written_down_and_a_restart_forgets_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    noticed: list[SessionTransition] = []

    async def push(transition: SessionTransition) -> None:
        noticed.append(transition)

    rig = await hub_rig(tmp_path, on_session_transition=push)
    say = Timeline()
    with caplog.at_level(logging.DEBUG):
        await publish(rig, state="running")
        await play(rig, *done(say))
        await publish(rig, state="idle", last_seq=say.seq)
        await until(lambda: bool(noticed))
    assert await told(rig.app) == [None, SAID, SAID]
    assert SAID not in caplog.text
    # What push, the voice assistant, task boards and connected apps read is the index's summary.
    assert SAID not in str(noticed)
    assert SAID not in str(await rig.index.list_sessions())
    await rig.hub.stop()
    await rig.index.close()
    for path in tmp_path.rglob("*"):
        assert SAID.encode() not in (path.read_bytes() if path.is_file() else b""), path.name
    with sqlite3.connect(tmp_path / "sessions.sqlite3") as database:
        assert SAID not in "\n".join(database.iterdump())

    restarted = Hub(rig.index, rig.devices)
    assert "activity" not in (await hello(rig, hub=restarted))["sessions"][0]
    await restarted.stop()


# ---- archived, removed, gone on elsewhere ----


@pytest.mark.asyncio
async def test_archiving_and_removing_a_session_take_its_line_away(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    for session in (SESSION, OTHER):
        say = Timeline()
        await publish(rig, session, state="running")
        await play(rig, *done(say), session=session)
    await settled()
    frames_of(rig.app)

    await publish(rig, archived=True, last_seq=3)
    await rig.hub.handle_device_frame(rig.device, {"type": "session.removed", "session_id": OTHER})
    await settled()

    (archived, removed) = frames_of(rig.app)
    assert archived["session"]["archived"] is True
    assert "activity" not in archived["session"]
    assert removed["type"] == "session.removed"
    assert rig.hub.activity.with_activity(
        "admin", session_summary(OTHER, rig.device_id)
    ) == session_summary(OTHER, rig.device_id)
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_removed_computer_leaves_nothing_even_of_a_session_removed_before_it(
    tmp_path: Path,
) -> None:
    """An event that comes after its session was removed is kept again, and no index knows of it."""
    rig = await hub_rig(tmp_path)
    say = Timeline()
    await publish(rig, state="running")
    await play(rig, say.started())
    await rig.hub.handle_device_frame(
        rig.device, {"type": "session.removed", "session_id": SESSION}
    )
    await play(rig, say.tool("a", "npm test"))
    summary = session_summary(SESSION, rig.device_id)
    assert rig.hub.activity.with_activity("admin", summary)["activity"]["text"] == "npm test"

    await rig.hub.forget_device_sessions(rig.device_id, "admin")

    assert rig.hub.activity.with_activity("admin", summary) == summary
    assert SESSION not in rig.hub._buffers
    await rig.hub.stop()


def test_the_state_wires_the_feed_into_the_hub_it_serves(state: GatewayState) -> None:
    assert state.hub.activity._broadcast == state.hub.broadcast_user
