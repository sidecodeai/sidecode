"""`session.file` through the gateway: a file of the computer, for the one who asked (A77)."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from .conftest import add_member, device_hello, drain_until, enroll_device, session_summary

SESSION = "ad2c9abb-4a1e-470a-835c-228778fc17f0"
ASK = {"type": "session.file", "id": "f-1", "session_id": SESSION, "path": "docs/plan.md"}
PIECE = {
    "path": "/work/docs/plan.md",
    "size": 7,
    "modified": 1788944400000,
    "kind": "text",
    "data": "IyBQbGFu",
    "next": None,
}


def _device_headers(enrolled: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {enrolled['device_token']}"}


def _hello(device: Any, enrolled: dict[str, Any], **said: Any) -> None:
    device.send_json(
        device_hello(sessions=[session_summary(SESSION, enrolled["device_id"])], **said)
    )
    device.receive_json()


def test_the_file_goes_to_the_connection_that_asked(
    client: TestClient, auth: dict[str, str]
) -> None:
    enrolled = enroll_device(client, auth)
    with client.websocket_connect("/ws/device", headers=_device_headers(enrolled)) as device:
        _hello(device, enrolled, files=True)
        with client.websocket_connect("/ws/app", headers=auth) as app:
            drain_until(app, "hello")
            app.send_json(ASK)
            asked = drain_until(device, "session.file")
            assert asked["path"] == ASK["path"]
            assert asked["device_id"] == enrolled["device_id"]
            device.send_json(
                {"type": "reply", "id": "f-1", "from": asked["from"], "ok": True, "result": PIECE}
            )
            assert drain_until(app, "reply")["result"] == PIECE


def test_a_file_of_another_accounts_session_is_unknown(
    client: TestClient, auth: dict[str, str]
) -> None:
    member = add_member(client, auth, "someone")
    enrolled = enroll_device(client, auth)
    with client.websocket_connect("/ws/device", headers=_device_headers(enrolled)) as device:
        _hello(device, enrolled, files=True)
        with client.websocket_connect("/ws/app", headers=member) as their_app:
            drain_until(their_app, "hello")
            their_app.send_json(ASK)
            reply = drain_until(their_app, "reply")
    assert reply["ok"] is False
    assert reply["error"]["code"] == "not_found"


def test_whether_a_device_shows_files_is_what_its_hello_said(
    client: TestClient, auth: dict[str, str]
) -> None:
    """Absent is not false: a client older than A77 never said."""
    enrolled = enroll_device(client, auth)
    for said, shown in (({}, None), ({"files": True}, True), ({"files": False}, False)):
        with client.websocket_connect("/ws/device", headers=_device_headers(enrolled)) as device:
            _hello(device, enrolled, **said)
            listed = client.get("/api/devices", headers=auth).json()["devices"][0]
        assert listed.get("files") is shown
