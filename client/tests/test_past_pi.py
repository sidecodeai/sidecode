"""A81: pi's older sessions, out of their files, with no pi running."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rc_client import tailing
from rc_client.agents.past import PastQuery, PastSession
from rc_client.agents.pi import past, runtime, session_file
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


def chain(*words: str) -> list[dict[str, Any]]:
    """A branch of messages behind a model and a thinking level, each entry on the one before."""
    model = {"type": "model_change", "id": "m0", "parentId": None, "provider": "xai"}
    effort = {"type": "thinking_level_change", "id": "t0", "parentId": "m0", "thinkingLevel": "low"}
    entries: list[dict[str, Any]] = [{**model, "modelId": "grok-4.6"}, effort]
    for number, said in enumerate(words):
        entries.append({**message(said, f"e{number}"), "parentId": entries[-1]["id"]})
    return entries


async def test_only_the_end_of_a_long_branch_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(past, "HISTORY_BYTES", 500)
    entries = chain("First", "Second " + "x" * 500, "Third", "Fourth")
    aside = {**message("On another branch " + "x" * 500, "s1"), "parentId": "e0"}
    # pi writes `type`, `id` and `parentId` first; one of another hand has them where it likes.
    last = dict(reversed(entries[-1].items()))
    path = session("s1", [*entries[:-1], aside, last])
    device = Device(tmp_path)

    opened = await device.open("s1", "pi")

    said = [event["text"].split()[0] for event in await device.history("s1")]
    assert said == ["Second", "Third", "Fourth"]
    assert (opened["model"], opened["effort"]) == ("xai/grok-4.6", "low"), "from before that"
    assert opened["title"] == "First"
    whole = session_file.branch("s1", str(path))
    assert [entry["id"] for entry in whole] == ["m0", "t0", "e0", "e1", "e2", "e3"]


async def test_a_row_too_long_to_read_costs_that_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tailing, "LONGEST_ROW", 400)
    monkeypatch.setattr(session_file, "LONGEST_ROW", 400)
    session("s1", chain("First", "Second " + "x" * 3000, "Third"))
    device = Device(tmp_path)
    [row] = (await device.page("pi"))["sessions"]
    assert row["title"] == "First"
    await device.open("s1", "pi")
    assert [event["text"] for event in await device.history("s1")] == ["First", "Third"]
