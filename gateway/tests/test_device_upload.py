"""`device.upload` through the gateway: a file of any size, piece by piece (A78)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from rc_gateway.budget import DEVICE_PIECE_BYTES
from rc_gateway.frames import MAX_ATTACHMENTS, MAX_FILES, UPLOAD_PIECE_CHARS

from .conftest import (
    HubRig,
    add_member,
    device_hello,
    drain_until,
    enroll_device,
    frames_of,
    hub_rig,
    session_summary,
)

SESSION = "ad2c9abb-4a1e-470a-835c-228778fc17f0"
UPLOAD = "5f0c1b7e9a3d4c68b2e7f1a90d6c4e83"
FULL_PIECE = "A" * UPLOAD_PIECE_CHARS


def _device_headers(enrolled: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {enrolled['device_token']}"}


def _piece(device_id: str, identifier: str = "u-1", **said: Any) -> dict[str, Any]:
    return {
        "type": "device.upload",
        "id": identifier,
        "device_id": device_id,
        "upload_id": UPLOAD,
        "offset": 0,
        "size": 50_000_000_000,
        "data": "AAAA",
        **said,
    }


def _refusals(rig: HubRig) -> list[tuple[str, str]]:
    replies = [frame for frame in frames_of(rig.app) if frame["type"] == "reply"]
    return [(reply["id"], reply["error"]["code"]) for reply in replies]


def test_a_piece_goes_to_the_device_it_names(client: TestClient, auth: dict[str, str]) -> None:
    """Whatever the file's size is: the gateway has no opinion on it."""
    enrolled = enroll_device(client, auth)
    ask = _piece(enrolled["device_id"])
    with client.websocket_connect("/ws/device", headers=_device_headers(enrolled)) as device:
        device.send_json(device_hello(uploads=True))
        device.receive_json()
        with client.websocket_connect("/ws/app", headers=auth) as app:
            drain_until(app, "hello")
            app.send_json(ask)
            asked = drain_until(device, "device.upload")
            assert {key: asked[key] for key in ask} == ask
            answer = {"type": "reply", "id": "u-1", "from": asked["from"], "ok": True}
            device.send_json({**answer, "result": {"received": 3}})
            assert drain_until(app, "reply")["result"] == {"received": 3}


def test_a_device_of_another_account_is_unknown(client: TestClient, auth: dict[str, str]) -> None:
    member = add_member(client, auth, "someone")
    enrolled = enroll_device(client, auth)
    with client.websocket_connect("/ws/device", headers=_device_headers(enrolled)) as device:
        device.send_json(device_hello(uploads=True))
        device.receive_json()
        with client.websocket_connect("/ws/app", headers=member) as their_app:
            drain_until(their_app, "hello")
            for kind in ("device.upload", "device.upload_cancel"):
                their_app.send_json({**_piece(enrolled["device_id"]), "type": kind})
                assert drain_until(their_app, "reply")["error"]["code"] == "not_found"


def test_whether_a_device_takes_pieces_is_what_its_hello_said(
    client: TestClient, auth: dict[str, str]
) -> None:
    enrolled = enroll_device(client, auth)
    for said, shown in (({}, None), ({"uploads": True}, True)):
        with client.websocket_connect("/ws/device", headers=_device_headers(enrolled)) as device:
            device.send_json(device_hello(**said))
            device.receive_json()
            listed = client.get("/api/devices", headers=auth).json()["devices"][0]
        assert listed.get("uploads") is shown


async def test_a_slow_computer_has_pieces_refused_and_keeps_its_link(tmp_path: Path) -> None:
    """Its queue is never read here: it is bounded, and a refused piece can come again."""
    rig = await hub_rig(tmp_path)
    room = DEVICE_PIECE_BYTES // UPLOAD_PIECE_CHARS
    for number in range(room + 2):
        frame = _piece(rig.device_id, f"p-{number}", data=FULL_PIECE)
        await rig.hub.handle_app_frame(rig.app, frame)
    assert _refusals(rig) == [(f"p-{room}", "timeout"), (f"p-{room + 1}", "timeout")]
    assert not rig.device.closed
    assert rig.hub.device_online(rig.device_id)

    # A message still goes to the computer, and once the pieces have left there is room again.
    await rig.hub.handle_app_frame(
        rig.app, {**_piece(rig.device_id, "stop"), "type": "device.dirs"}
    )
    rig.device.drain()
    assert (rig.device.pieces.held, rig.hub._pieces.held) == (0, 0)
    await rig.hub.handle_app_frame(rig.app, _piece(rig.device_id, "again", data=FULL_PIECE))
    assert _refusals(rig) == []
    await rig.hub.stop()


async def test_a_piece_is_held_to_its_size(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    await rig.hub.handle_app_frame(rig.app, _piece(rig.device_id, data=FULL_PIECE + "AAAA"))
    assert _refusals(rig) == [("u-1", "too_large")]
    await rig.hub.stop()


async def test_a_message_names_more_files_than_it_can_carry(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    await rig.hub._store_session(rig.device_id, session_summary(SESSION, rig.device_id))
    named = {"name": "clip.mp4", "mime": "video/mp4", "upload_id": UPLOAD}
    carried = {"name": "a.txt", "mime": "text/plain", "data_base64": "QQ=="}
    send = {"type": "session.send", "session_id": SESSION, "text": "", "mode": "auto"}
    for identifier, files in (
        ("named", [named] * MAX_FILES),
        ("both", [named] * 20 + [carried] * MAX_ATTACHMENTS),
        ("too-many", [named] * (MAX_FILES + 1)),
        ("too-heavy", [carried] * (MAX_ATTACHMENTS + 1)),
    ):
        await rig.hub.handle_app_frame(rig.app, {**send, "id": identifier, "attachments": files})
    assert _refusals(rig) == [("too-many", "too_large"), ("too-heavy", "too_large")]
    await rig.hub.stop()
