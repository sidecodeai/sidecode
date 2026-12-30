"""What the tests of the line through the whole gateway share: a session, and what is told."""

from __future__ import annotations

import asyncio
from typing import Any

from rc_gateway.connections import AppConnection
from rc_gateway.hub import Hub
from rc_gateway.users import UserRecord

from ..conftest import HubRig, frames_of, session_summary
from .events import Event

SESSION = "ac730000-2222-4333-8444-555555555555"
#: Said in the turn these tests play, and looked for wherever it must not be.
SAID = "The refresh window is two seconds"


async def play(rig: HubRig, *events: Event, session: str = SESSION) -> None:
    for event in events:
        await rig.hub.handle_device_frame(
            rig.device, {"type": "session.event", "session_id": session, "event": event}
        )


async def publish(rig: HubRig, session: str = SESSION, **overrides: Any) -> None:
    summary = session_summary(session, rig.device_id, **overrides)
    await rig.hub.handle_device_frame(rig.device, {"type": "session.updated", "session": summary})


async def settled() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def told(app: AppConnection) -> list[Any]:
    """The activities an app was sent, in the order they came, over whichever frame."""
    await settled()
    return [_words(frame) for frame in frames_of(app) if _carries(frame)]


def _carries(frame: dict[str, Any]) -> bool:
    return frame["type"] in ("session.activity", "session.updated")


def _words(frame: dict[str, Any]) -> Any:
    holder = frame if frame["type"] == "session.activity" else frame["session"]
    activity = holder.get("activity")
    return None if activity is None else activity.get("text") or activity["kind"]


async def hello(rig: HubRig, username: str = "admin", hub: Hub | None = None) -> dict[str, Any]:
    """What an app of the account is sent first."""
    account = UserRecord(username, role="admin", state="active", created_at=1, last_login_at=None)
    return await (hub or rig.hub).app_hello_payload(
        account, "1", stt={}, polish={}, board={}, suggestions={}, apps={}, preferences={}
    )
