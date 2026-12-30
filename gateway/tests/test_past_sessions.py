"""A81: looking through an agent's past sessions on a computer, and bringing one into the list.

`device.sessions` and `session.open` go to the device they name, for its owner alone. A page of past
sessions is titles and folders of a person's work, so the gateway keeps nothing of it and logs
nothing of it, at no level. A session that was opened is then like any other: it is indexed under
the time it was last used, watched, and its history is the device's to give.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway.hub import SessionTransition
from rc_gateway.push import transition_kind

from .catch_up_support import Watching, blocks, history_reply, history_request, next_request
from .conftest import (
    HubRig,
    add_member,
    another_device,
    collect_until,
    device_hello,
    drain_until,
    enroll_device,
    fake_app,
    frames_of,
    hub_rig,
    session_summary,
)

OPENED = "0b1e6f4a-93c7-4d25-8e1f-6a5b7c8d9e02"
RECENT = "11111111-2222-4333-8444-555555555555"
OLDER = "22222222-3333-4444-8555-666666666666"
UNKNOWN_DEVICE = "7c1e9a2b-4d3f-4e8a-9b6c-5d2e1f0a3b4c"
#: When the session was last used, between the two others and long before the test.
LAST_USED = 1_700_000_000_000
LAST_SEQ = 214
LOOK: dict[str, Any] = {
    "type": "device.sessions",
    "id": "look-1",
    "agent": "claude",
    "query": "zebra crossing",
    "cwd": "/Users/me/quokka",
    "cursor": "walrus-cursor",
    "limit": 2,
}
OPEN: dict[str, Any] = {
    "type": "session.open",
    "id": "open-1",
    "agent": "claude",
    "session_id": OPENED,
}
PAGE: dict[str, Any] = {
    "sessions": [
        {
            "session_id": OPENED,
            "agent": "claude",
            "cwd": "/Users/me/pelican",
            "title": "Narwhal migration",
            "updated_at": LAST_USED,
            "branch": "feature/okapi",
            "listed": False,
        }
    ],
    "next": "ibex-cursor",
}
#: A word of each thing a person's work is told by, in the request and in the answer.
PRIVATE = ("zebra", "quokka", "walrus", "pelican", "Narwhal", "okapi", "ibex")


def _headers(enrolled: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {enrolled['device_token']}"}


def _answer(asked: dict[str, Any], **outcome: Any) -> dict[str, Any]:
    return {"type": "reply", "id": asked["id"], "from": asked["from"], **outcome}


def opened(device_id: str, **said: Any) -> dict[str, Any]:
    """The session as a device brings it into the list: at rest, with nobody holding it."""
    fields = {"control": "none", "origin": "terminal", "updated_at": LAST_USED}
    return session_summary(OPENED, device_id, **{**fields, "last_seq": LAST_SEQ, **said})


async def _update(rig: HubRig, session: dict[str, Any]) -> None:
    await rig.hub.handle_device_frame(rig.device, {"type": "session.updated", "session": session})


# ---- whose device it is ----


@pytest.mark.parametrize("wanted", [LOOK, OPEN], ids=["look", "open"])
def test_the_wantedgoes_to_the_device_it_names_and_its_answer_to_who_asked(
    wanted: dict[str, Any], client: TestClient, auth: dict[str, str]
) -> None:
    enrolled = enroll_device(client, auth)
    device_id = enrolled["device_id"]
    result = PAGE if wanted is LOOK else {"session": opened(device_id)}
    with client.websocket_connect("/ws/device", headers=_headers(enrolled)) as device:
        device.send_json(device_hello())
        device.receive_json()
        with (
            client.websocket_connect("/ws/app", headers=auth) as app,
            client.websocket_connect("/ws/app", headers=auth) as other,
        ):
            drain_until(app, "hello")
            drain_until(other, "hello")
            app.send_json({**wanted, "device_id": device_id})
            asked = drain_until(device, wanted["type"])
            assert asked == {**wanted, "device_id": device_id, "from": asked["from"]}
            device.send_json(_answer(asked, ok=True, result=result))
            assert drain_until(app, "reply") == {
                "type": "reply",
                "id": wanted["id"],
                "ok": True,
                "result": result,
            }
            device.send_json({"type": "agents.updated", "agents": []})
            seen = collect_until(other, "device.updated")
    assert "reply" not in {frame["type"] for frame in seen}


@pytest.mark.parametrize("wanted", [LOOK, OPEN], ids=["look", "open"])
async def test_a_device_that_is_not_the_accounts_is_unknown_and_hears_nothing(
    wanted: dict[str, Any], tmp_path: Path
) -> None:
    rig = await hub_rig(tmp_path)
    theirs = await another_device(rig, account="alice")
    frames_of(rig.app)
    # Theirs is indexed under the very session that is asked for, and still answers nothing.
    await rig.hub.handle_device_frame(
        theirs, {"type": "session.updated", "session": opened(theirs.device_id)}
    )
    frames_of(theirs)
    for named, code in (
        ({"device_id": theirs.device_id}, "not_found"),
        ({"device_id": UNKNOWN_DEVICE}, "not_found"),
        ({}, "bad_request"),
    ):
        await rig.hub.handle_app_frame(rig.app, {**wanted, **named})
        (reply,) = frames_of(rig.app)
        assert (reply["ok"], reply["error"]["code"]) == (False, code)
    assert frames_of(theirs) == []
    await rig.hub.stop()


@pytest.mark.parametrize("wanted", [LOOK, OPEN], ids=["look", "open"])
async def test_an_older_device_says_itself_that_it_cannot(
    wanted: dict[str, Any], tmp_path: Path
) -> None:
    rig = await hub_rig(tmp_path)
    frames_of(rig.app)
    await rig.hub.handle_app_frame(rig.app, {**wanted, "device_id": rig.device_id})
    asked = await next_request(rig.device, wanted["type"])
    assert asked is not None
    error = {"code": "unsupported", "message": f"unknown request {wanted['type']}"}
    await rig.hub.handle_device_frame(rig.device, _answer(asked, ok=False, error=error))
    assert frames_of(rig.app) == [
        {"type": "reply", "id": wanted["id"], "ok": False, "error": error}
    ]
    await rig.hub.stop()


# ---- nothing of a page is kept ----


async def test_a_page_of_past_sessions_is_neither_kept_nor_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    rig = await hub_rig(tmp_path)
    other = await another_device(rig)
    leaving = fake_app()
    await rig.hub.attach_app(leaving)
    frames_of(rig.app)
    with caplog.at_level(logging.DEBUG):
        await rig.hub.handle_app_frame(rig.app, {**LOOK, "device_id": rig.device_id})
        asked = await next_request(rig.device, "device.sessions")
        assert asked is not None
        page = _answer(asked, ok=True, result=PAGE)
        # From a device that was not asked, then the answer, then the answer once more.
        await rig.hub.handle_device_frame(other, page, size=900)
        await rig.hub.handle_device_frame(rig.device, page, size=900)
        await rig.hub.handle_device_frame(rig.device, page, size=900)
        # One whose app is gone by the time it comes, and a request nobody could answer.
        await rig.hub.handle_app_frame(leaving, {**LOOK, "device_id": rig.device_id})
        late = await next_request(rig.device, "device.sessions")
        assert late is not None
        await rig.hub.detach_app(leaving)
        await rig.hub.handle_device_frame(rig.device, _answer(late, ok=True, result=PAGE))
        await rig.hub.handle_app_frame(rig.app, {**LOOK, "id": "", "device_id": rig.device_id})
        await rig.hub.handle_app_frame(rig.app, {**LOOK, "device_id": UNKNOWN_DEVICE})

    answered = [frame for frame in frames_of(rig.app) if frame.get("ok") is True]
    assert [frame["result"] for frame in answered] == [PAGE]
    assert await rig.index.list_sessions() == []
    assert await rig.index.owner(OPENED) is None
    messages = {record.getMessage() for record in caplog.records}
    assert {"reply from the wrong device dropped", "late reply dropped"} <= messages
    logged = "".join(str(vars(record)) for record in caplog.records)
    assert [word for word in PRIVATE if word in logged] == []
    await rig.hub.stop()
    stored = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert [word for word in PRIVATE if word.encode() in stored] == []


# ---- a session that was opened ----


async def test_an_opened_session_stands_in_the_list_where_it_was_last_used(tmp_path: Path) -> None:
    pushed: list[SessionTransition] = []

    async def push(transition: SessionTransition) -> None:
        pushed.append(transition)

    rig = await hub_rig(tmp_path, on_session_transition=push)
    for session_id, moment in ((OLDER, LAST_USED - 1), (RECENT, LAST_USED + 1)):
        await _update(rig, session_summary(session_id, rig.device_id, updated_at=moment))
    frames_of(rig.app)
    await rig.hub.handle_app_frame(rig.app, {**OPEN, "device_id": rig.device_id})
    asked = await next_request(rig.device, "session.open")
    assert asked is not None
    await _update(rig, opened(rig.device_id))
    await rig.hub.handle_device_frame(
        rig.device, _answer(asked, ok=True, result={"session": opened(rig.device_id)})
    )

    updated, reply = frames_of(rig.app)
    assert updated == {"type": "session.updated", "session": opened(rig.device_id)}
    assert reply["result"]["session"] == updated["session"]
    listed = await rig.index.list_sessions()
    assert [item["session_id"] for item in listed] == [RECENT, OPENED, OLDER]
    assert (listed[1]["updated_at"], listed[1]["last_seq"]) == (LAST_USED, LAST_SEQ)
    assert pushed == []
    await rig.hub.stop()


async def test_an_opened_session_is_watched_and_its_history_comes_from_the_device(
    tmp_path: Path,
) -> None:
    rig = await hub_rig(tmp_path, fetch_timeout=5.0)
    watching = Watching(rig.app)
    await _update(rig, opened(rig.device_id))
    subscribe = {"type": "session.subscribe", "session_id": OPENED}

    # An app that holds nothing of it pages the history itself, as it does for any session.
    await rig.hub.handle_app_frame(rig.app, {**subscribe, "id": "s1"})
    first = (await watching.wait_reply("s1"))["result"]
    assert (first["session"]["last_seq"], first["events"], first["resync"]) == (LAST_SEQ, [], False)
    page = {"type": "session.history", "id": "h1", "session_id": OPENED, "limit": 200}
    await rig.hub.handle_app_frame(rig.app, {**page, "brief": True})
    asked = await history_request(rig.device)
    assert asked is not None and asked["brief"] is True
    older = blocks(15, LAST_SEQ)
    await rig.hub.handle_device_frame(rig.device, history_reply(asked, older, has_more=True))
    assert (await watching.wait_reply("h1"))["result"] == {"events": older, "has_more": True}

    # One that has the first part of it is given the rest by the device.
    await rig.hub.handle_app_frame(rig.app, {**subscribe, "id": "s2", "since_seq": 200})
    missed = await history_request(rig.device)
    assert missed is not None and missed["after_seq"] == 200
    await rig.hub.handle_device_frame(rig.device, history_reply(missed, blocks(201, LAST_SEQ)))
    second = (await watching.wait_reply("s2"))["result"]
    assert second["resync"] is False
    assert [event["seq"] for event in second["events"]] == list(range(201, LAST_SEQ + 1))

    # What it does from here on is streamed.
    event = blocks(LAST_SEQ + 1, LAST_SEQ + 1)[0]
    await rig.hub.handle_device_frame(
        rig.device, {"type": "session.event", "session_id": OPENED, "event": event}
    )
    assert watching.events(OPENED) == [LAST_SEQ + 1]
    await rig.hub.stop()


async def test_opening_an_archived_session_takes_it_out_of_the_archive(tmp_path: Path) -> None:
    pushed: list[SessionTransition] = []

    async def push(transition: SessionTransition) -> None:
        pushed.append(transition)

    rig = await hub_rig(tmp_path, on_session_transition=push)
    await _update(rig, opened(rig.device_id, archived=True, state="stopped"))
    assert await rig.index.list_sessions(archived=False) == []
    await rig.hub.handle_app_frame(rig.app, {**OPEN, "device_id": rig.device_id})
    asked = await next_request(rig.device, "session.open")
    assert asked is not None
    frames_of(rig.app)
    await _update(rig, opened(rig.device_id))
    await rig.hub.handle_device_frame(
        rig.device, _answer(asked, ok=True, result={"session": opened(rig.device_id)})
    )

    updated, reply = frames_of(rig.app)
    assert updated["session"]["archived"] is reply["result"]["session"]["archived"] is False
    (listed,) = await rig.index.list_sessions(archived=False)
    assert (listed["session_id"], listed["updated_at"]) == (OPENED, LAST_USED)
    assert await rig.index.list_sessions(archived=True) == []
    # Nothing says that the session waits to be looked at, and no push that a turn has ended.
    assert "unseen" not in listed
    await rig.hub.stop()
    assert [transition_kind(item.previous_state, item.state) for item in pushed] == [None]


# ---- what the gateway does not read ----


def test_the_capability_and_what_commands_say_of_themselves_pass_through(
    client: TestClient, auth: dict[str, str]
) -> None:
    """`past_sessions` (A81), `aliases` (A80) and `anytime` (A82) are the device's and the apps'."""
    enrolled = enroll_device(client, auth)
    hello = device_hello(sessions=[session_summary(RECENT, enrolled["device_id"])])
    hello["agents"][0]["capabilities"] += ["commands", "past_sessions"]
    commands = [
        {"name": "status", "description": "How it stands", "anytime": True},
        {"name": "review", "description": "Review", "group": "Plugins", "aliases": ["cr"]},
    ]
    with client.websocket_connect("/ws/device", headers=_headers(enrolled)) as device:
        device.send_json(hello)
        device.receive_json()
        with client.websocket_connect("/ws/app", headers=auth) as app:
            (seen,) = drain_until(app, "hello")["devices"]
            assert seen["agents"] == hello["agents"]
            app.send_json({"type": "session.commands", "id": "c1", "session_id": RECENT})
            asked = drain_until(device, "session.commands")
            device.send_json(_answer(asked, ok=True, result={"commands": commands}))
            assert drain_until(app, "reply")["result"] == {"commands": commands}


def test_a_member_never_opens_a_session_on_another_accounts_device(
    client: TestClient, auth: dict[str, str]
) -> None:
    member = add_member(client, auth, "alice")
    mine = enroll_device(client, auth)
    with client.websocket_connect("/ws/device", headers=_headers(mine)) as device:
        device.send_json(device_hello())
        device.receive_json()
        with client.websocket_connect("/ws/app", headers=member) as intruder:
            drain_until(intruder, "hello")
            for wanted in (LOOK, OPEN):
                intruder.send_json({**wanted, "device_id": mine["device_id"]})
                assert drain_until(intruder, "reply")["error"]["code"] == "not_found"
