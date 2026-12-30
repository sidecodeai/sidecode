"""A81: pi's older sessions, out of their files, with no pi running."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from rc_client.agents.past import PastQuery, PastSession
from rc_client.agents.pi import past, runtime
from tests.helpers import event_validator
from tests.past_helpers import JUNE, MINUTE, Device, iso, written

BRANCH = json.loads((Path(__file__).parent / "fixtures" / "pi" / "branch.json").read_text())


def session(session_id: str, entries: list[dict[str, Any]], *, at: int = JUNE) -> Path:
    header = {"type": "session", "version": 3, "id": session_id, "cwd": "/work/app"}
    path = runtime.sessions_dir() / "--work-app--" / f"2026-06-01T00-00-00-000Z_{session_id}.jsonl"
    return written(path, [{**header, "timestamp": iso(JUNE)}, *entries], at)


def message(words: str, entry_id: str = "a1") -> dict[str, Any]:
    said = {"role": "user", "content": [{"type": "text", "text": words}], "timestamp": JUNE}
    return {"type": "message", "id": entry_id, "parentId": None, "message": said}


def name(words: str) -> dict[str, Any]:
    return {"type": "session_info", "id": "n1", "parentId": "a1", "name": words}


def test_the_title_is_the_last_name_or_the_first_message() -> None:
    session("a", [name("Old"), message("Say hi"), name("New")], at=JUNE + 2)
    session("b", [message("Say hi")], at=JUNE + 1)
    session("c", [name("Nobody spoke")])
    assert past.page(PastQuery(limit=9)).sessions == [
        PastSession("a", "/work/app", "New", JUNE + 2, JUNE, named=True),
        PastSession("b", "/work/app", "Say hi", JUNE + 1, JUNE),
    ]


async def test_an_opened_session_replays_its_branch_and_has_its_settings(tmp_path: Path) -> None:
    session("s1", BRANCH, at=JUNE + MINUTE)
    device = Device(tmp_path)
    opened = await device.open("s1", "pi")
    assert (opened["model"], opened["effort"]) == ("xai/grok-4.6", "low")
    assert opened["updated_at"] == JUNE + MINUTE
    events = await device.history("s1")
    assert events[0]["text"].startswith("Run the bash command")
    assert events[0]["ts"] == 1789323643923, "the time pi wrote it at"
    assert "tool_call" in [event["kind"] for event in events]
    for event in events:
        event_validator().validate(event)
