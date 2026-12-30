"""A83 through the real gateway: `suggestion.get` is the gateway's, and what it holds leaves with
the preference, the session, the device and the account."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator, Sized
from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway.app import create_app
from rc_gateway.board.policy import OperatorPolicy
from rc_gateway.frames import FORWARDED_TYPES, ok_reply
from rc_gateway.state import GatewayState
from rc_gateway.suggestions import mount_suggestions
from rc_gateway.suggestions.outcome import NONE, Suggestion, without

from ..conftest import (
    FIXTURE_DIR,
    PASSWORD,
    add_member,
    device_hello,
    drain_until,
    enroll_device,
    session_summary,
    sign_in,
)
from .fakes import TEXT, Suggesting, waiting

SESSION = "ad2c9abb-4a1e-470a-835c-228778fc17f0"


@pytest.fixture
def model() -> Suggesting:
    return Suggesting()


@pytest.fixture
def suggesting(
    state: GatewayState, model: Suggesting, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """A gateway that suggests replies, on a model that is a fake."""
    monkeypatch.delenv("SUGGEST_MODEL", raising=False)
    app = create_app(state)
    mount_suggestions(state, policy=OperatorPolicy(model))
    with TestClient(app) as client:
        yield client


def auth_of(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {sign_in(client, 'admin', PASSWORD)}"}


def turn(client: TestClient, auth: dict[str, str], on: bool) -> None:
    response = client.patch("/api/preferences", json={"suggestions": on}, headers=auth)
    assert response.status_code == 200, response.text


def ask(app: Any, session_id: str = SESSION, identifier: str = "s1") -> None:
    app.send_json({"type": "suggestion.get", "id": identifier, "session_id": session_id})


def told(app: Any) -> dict[str, Any]:
    frame: dict[str, Any] = drain_until(app, "reply")
    return frame


def gone_soon(kept: Sized) -> None:
    """What the gateway keeps is let go of on its own loop, soon after a socket's frame or end."""
    deadline = time.monotonic() + 10
    while len(kept) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(kept) == 0


def answer_history(device: Any) -> None:
    """The device's part: one page of brief history, which the gateway asks for itself."""
    asked = drain_until(device, "session.history")
    assert (asked["from"], asked["brief"], asked["limit"]) == ("gateway", True, 200)
    device.send_json(
        {
            "type": "reply",
            "id": asked["id"],
            "from": "gateway",
            "ok": True,
            "result": {"events": waiting(), "has_more": False},
        }
    )


def test_a_suggestion_is_asked_of_the_gateway_and_forgotten_with_the_preference(
    suggesting: TestClient, model: Suggesting
) -> None:
    assert "suggestion.get" not in FORWARDED_TYPES
    auth = auth_of(suggesting)
    enrolled = enroll_device(suggesting, auth)
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    summary = session_summary(SESSION, enrolled["device_id"], last_seq=2)
    with (
        suggesting.websocket_connect("/ws/device", headers=headers) as device,
        suggesting.websocket_connect("/ws/app", headers=auth) as app,
    ):
        assert drain_until(app, "hello")["suggestions"] == {"enabled": True}
        device.send_json(device_hello(sessions=[summary]))
        drain_until(device, "preferences")
        ask(app)
        assert told(app)["result"] == {"text": None, "reason": "off"}
        turn(suggesting, auth, True)
        drain_until(device, "preferences")
        ask(app)
        # The socket goes on meanwhile: a request sent after it is not kept waiting.
        app.send_json({"type": "session.commands", "id": "c1", "session_id": SESSION})
        frames = [device.receive_json() for _ in range(2)]
        assert {frame["type"] for frame in frames} == {"session.history", "session.commands"}
        asked = next(frame for frame in frames if frame["type"] == "session.history")
        result = {"events": waiting(), "has_more": False}
        device.send_json(
            {"type": "reply", "id": asked["id"], "from": "gateway", "ok": True, "result": result}
        )
        assert told(app) == {
            "type": "reply",
            "id": "s1",
            "ok": True,
            "result": {"text": TEXT, "reason": None},
        }
        turn(suggesting, auth, False)
        ask(app)
        assert told(app)["result"] == {"text": None, "reason": "off"}
        assert len(model.calls) == 1
        # Turned on again, the state is asked about anew: what was held is gone.
        turn(suggesting, auth, True)
        ask(app)
        answer_history(device)
        assert told(app)["result"]["text"] == TEXT
        assert len(model.calls) == 2
    assert suggesting.get("/api/config", headers=auth).json()["suggestions"] == {"enabled": True}


def test_a_socket_that_closes_leaves_no_request_waiting(
    suggesting: TestClient, state: GatewayState
) -> None:
    auth = auth_of(suggesting)
    turn(suggesting, auth, True)
    enrolled = enroll_device(suggesting, auth)
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    summary = session_summary(SESSION, enrolled["device_id"], last_seq=2)
    service = state.suggestions
    assert service is not None
    with suggesting.websocket_connect("/ws/device", headers=headers) as device:
        device.send_json(device_hello(sessions=[summary]))
        drain_until(device, "preferences")
        with suggesting.websocket_connect("/ws/app", headers=auth) as app:
            ask(app)
            drain_until(device, "session.history")
            assert len(service._waiting) == 1
        gone_soon(service._waiting)


def test_a_gateway_that_suggests_none_answers_unsupported(
    client: TestClient, auth: dict[str, str]
) -> None:
    assert client.get("/api/config", headers=auth).json()["suggestions"] == {"enabled": False}
    with client.websocket_connect("/ws/app", headers=auth) as app:
        assert drain_until(app, "hello")["suggestions"] == {"enabled": False}
        ask(app)
        assert told(app)["error"]["code"] == "unsupported"


def test_another_accounts_session_is_not_found(suggesting: TestClient, model: Suggesting) -> None:
    auth = auth_of(suggesting)
    enrolled = enroll_device(suggesting, auth)
    member = add_member(suggesting, auth, "grace")
    turn(suggesting, member, True)
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    summary = session_summary(SESSION, enrolled["device_id"], last_seq=2)
    with (
        suggesting.websocket_connect("/ws/device", headers=headers) as device,
        suggesting.websocket_connect("/ws/app", headers=member) as app,
    ):
        device.send_json(device_hello(sessions=[summary]))
        drain_until(device, "preferences")
        drain_until(app, "hello")
        for session_id in (SESSION, "00000000-0000-4000-8000-000000000000"):
            ask(app, session_id)
            assert told(app)["error"]["code"] == "not_found"
        app.send_json({"type": "suggestion.get", "id": "s2"})
        assert told(app)["error"]["code"] == "bad_request"
    assert model.calls == []


def test_what_is_held_leaves_when_the_conversation_goes_on(
    suggesting: TestClient, state: GatewayState, model: Suggesting
) -> None:
    auth = auth_of(suggesting)
    turn(suggesting, auth, True)
    enrolled = enroll_device(suggesting, auth)
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    service = state.suggestions
    assert service is not None
    summary = session_summary(SESSION, enrolled["device_id"], last_seq=2)

    def suggested(device: Any, app: Any) -> None:
        ask(app)
        answer_history(device)
        assert told(app)["result"]["text"] == TEXT
        assert len(service._held) == 1

    with suggesting.websocket_connect("/ws/app", headers=auth) as app:
        with suggesting.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json(device_hello(sessions=[summary]))
            drain_until(device, "preferences")
            drain_until(app, "session.updated")
            suggested(device, app)
            running = {**summary, "state": "running", "last_seq": 3}
            device.send_json({"type": "session.updated", "session": running})
            drain_until(app, "session.updated")
            ask(app)
            assert told(app)["result"]["reason"] == "not_waiting"
            assert len(service._held) == 0
            idle = {**summary, "last_seq": 4}
            device.send_json({"type": "session.updated", "session": idle})
            drain_until(app, "session.updated")
            suggested(device, app)
        # The device comes back with the session as it was: the same answer, and no second call.
        with suggesting.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json(device_hello(sessions=[idle]))
            drain_until(device, "preferences")
            ask(app)
            assert told(app)["result"]["text"] == TEXT
            assert len(service._held) == 1 and len(model.calls) == 2
        # It went on while the device was away, and nobody asked since.
        with suggesting.websocket_connect("/ws/device", headers=headers) as device:
            device.send_json(device_hello(sessions=[{**summary, "last_seq": 9}]))
            drain_until(device, "preferences")
            gone_soon(service._held)


@pytest.mark.parametrize("removed", ["session", "device", "account"])
def test_what_is_held_leaves_with_its_session_device_and_account(
    suggesting: TestClient, state: GatewayState, removed: str
) -> None:
    auth = auth_of(suggesting)
    member = add_member(suggesting, auth, "grace")
    turn(suggesting, member, True)
    enrolled = enroll_device(suggesting, member)
    device_id = enrolled["device_id"]
    headers = {"Authorization": f"Bearer {enrolled['device_token']}"}
    service = state.suggestions
    assert service is not None
    summary = session_summary(SESSION, device_id, last_seq=2)
    with suggesting.websocket_connect("/ws/device", headers=headers) as device:
        device.send_json(device_hello(sessions=[summary]))
        drain_until(device, "preferences")
        with suggesting.websocket_connect("/ws/app", headers=member) as app:
            drain_until(app, "hello")
            ask(app)
            answer_history(device)
            assert told(app)["result"]["text"] == TEXT
            assert len(service._held) == 1
            if removed == "session":
                device.send_json({"type": "session.removed", "session_id": SESSION})
                drain_until(app, "session.removed")
            elif removed == "device":
                gone = suggesting.delete(f"/api/devices/{device_id}", headers=member)
                assert gone.status_code == 200, gone.text
            else:
                gone = suggesting.delete("/api/users/grace", headers=auth)
                assert gone.status_code == 200, gone.text
            assert len(service._held) == 0


def test_a_disabled_accounts_suggestions_end(
    suggesting: TestClient, state: GatewayState, monkeypatch: pytest.MonkeyPatch
) -> None:
    ended: list[str] = []
    service = state.suggestions
    assert service is not None
    auth = auth_of(suggesting)
    add_member(suggesting, auth, "grace")
    monkeypatch.setattr(service, "end_account", ended.append)
    response = suggesting.patch("/api/users/grace", json={"state": "disabled"}, headers=auth)
    assert response.status_code == 200, response.text
    assert ended == ["grace"]


@pytest.mark.skipif(not FIXTURE_DIR.is_dir(), reason="protocol/fixtures is not in this checkout")
def test_the_worked_examples_are_what_the_gateway_answers() -> None:
    frames = {
        name: json.loads((FIXTURE_DIR / "app" / name).read_text(encoding="utf-8"))
        for name in ("reply.suggestion.get.json", "reply.suggestion.get.none.json")
    }
    text, none = frames.values()
    assert ok_reply(text["id"], Suggestion(text["result"]["text"]).view()) == text
    assert ok_reply(none["id"], without(NONE).view()) == none
