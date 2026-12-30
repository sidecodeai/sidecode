"""Half a character, which JSON can spell and UTF-8 cannot, in all that the agents leave and say."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.codex import runtime as codex_runtime
from rc_client.agents.past import OpenedSession
from rc_client.config import MirrorConfig
from rc_client.jsontext import as_object, loads, whole
from rc_client.models import now_ms
from rc_client.sessions.channel import SessionChannel
from rc_client.sessions.mirror import MirrorService
from tests import test_past_codex, test_past_grok, test_past_pi
from tests.past_helpers import JUNE, MINUTE, Device, assistant, text, transcript, user
from tests.test_codex_daemon_sessions import THREAD
from tests.test_past_sessions import scan

HALF = "\ud83d"
SAID = f"Look at this {HALF}"
SEEN = "Look at this \ufffd"


def spelled(path: Path, was: str) -> Path:
    """The file with `was` in it as the agents write such a character: as an escape."""
    stamp = path.stat().st_mtime_ns
    path.write_text(path.read_text(encoding="utf-8").replace(was, "\\ud83d"), encoding="utf-8")
    os.utime(path, ns=(stamp, stamp))
    return path


def claude() -> str:
    call = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "echo HALF"}}
    rows = [
        user("Look at this HALF", JUNE),
        assistant(call, JUNE + 1000, "m2"),
        assistant(text("Last HALF"), JUNE + 2000, "m3"),
    ]
    spelled(transcript("claude-1", rows), "HALF")
    return "claude-1"


def codex() -> str:
    root = codex_runtime.CODEX_HOME
    spelled(test_past_codex.rollout(root, THREAD, "Look at this HALF", JUNE), "HALF")
    return THREAD


def grok() -> str:
    said = test_past_grok.chunk(1, JUNE, "user_message_chunk", "Look at this HALF")
    answer = test_past_grok.chunk(2, JUNE + MINUTE, "agent_message_chunk", "Last HALF")
    test_past_grok.session("grok-1", [said, answer])
    spelled(test_past_grok.folder("grok-1") / "updates.jsonl", "HALF")
    return "grok-1"


def pi() -> str:
    spelled(test_past_pi.session("pi-1", [test_past_pi.message("Look at this HALF")]), "HALF")
    return "pi-1"


@pytest.mark.parametrize(
    ("agent", "left"), [("claude", claude), ("codex", codex), ("grok", grok), ("pi", pi)]
)
async def test_an_older_session_with_one_is_listed_and_opened_whole(
    tmp_path: Path, agent: str, left: Any
) -> None:
    session_id = left()
    device = Device(tmp_path)
    page = await device.page(agent)
    assert [row["title"] for row in page["sessions"]] == [SEEN]
    assert (await device.open(session_id, agent))["title"] == SEEN
    events = await device.history(session_id)
    assert events[0]["text"] == SEEN
    assert len(events) == {"claude": 3, "codex": 2, "grok": 2, "pi": 1}[agent]
    json.dumps([page, device.hub.snapshot(), device.frames], ensure_ascii=False).encode("utf-8")


async def test_a_session_that_a_terminal_goes_on_with_is_followed_past_one(tmp_path: Path) -> None:
    transcript("live", [user("Hello")])
    device = Device(tmp_path)
    mirror = MirrorService(device.hub, MirrorConfig(max_sessions=5, max_age_days=14))
    await device.open("live")
    more = [
        user("Look at this HALF", now_ms(), "u2"),
        assistant(text("Now HALF"), now_ms(), "m2"),
        assistant(text("And on."), now_ms(), "m3"),
    ]
    spelled(transcript("live", more, at=now_ms()), "HALF")
    await scan(mirror)
    said = [event["text"] for event in await device.history("live")]
    assert said == ["Hello", SEEN, "Now \ufffd", "And on."]


async def test_a_running_session_s_words_are_whole_wherever_they_come_from(tmp_path: Path) -> None:
    """Claude's SDK reads its process itself, so its messages reach the channel as they came."""
    device = Device(tmp_path)
    transcript("s1", [user("Hello")])
    await device.open("s1")
    channel = device.hub.entry("s1").channel
    await channel.set_meta(title=SAID, model="opus")
    await channel.emit("tool_call", block_id="t1", tool="Bash", input={"command": SAID})
    await channel.emit("notice", level="info", text=SAID)
    # Two halves that come in two pieces are the character they were.
    await channel.emit_delta("assistant_text", "a1", "\ud83d")
    await channel.emit_delta("assistant_text", "a1", "\ude00")
    await channel.flush_all()
    assert device.hub.entry("s1").session.title == SEEN
    events = [frame["event"] for frame in device.said("session.event")]
    assert [event["delta"] for event in events if "delta" in event] == ["\U0001f600"]
    json.dumps([device.hub.snapshot(), device.frames], ensure_ascii=False).encode("utf-8")
    assert [event["kind"] for event in await device.history("s1")][1:] == ["tool_call", "notice"]


async def test_an_opening_that_fails_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    transcript("s1", [user("Hello"), assistant(text("Hi"), JUNE + 1)])
    device = Device(tmp_path)
    record = SessionChannel._record

    def full(channel: SessionChannel, kind: str, fields: dict[str, Any]) -> dict[str, Any]:
        if kind == "assistant_text":
            raise OSError("no space left")
        return record(channel, kind, fields)

    with monkeypatch.context() as patch:
        patch.setattr(SessionChannel, "_record", full)
        with pytest.raises(OSError, match="no space"):
            await device.open("s1")
        assert "s1" not in device.hub.entries
        assert device.frames == []
    await device.open("s1")
    assert [event["text"] for event in await device.history("s1")] == ["Hello", "Hi"]


async def test_a_listed_session_whose_filling_fails_is_filled_by_the_next_opening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    transcript("s1", [user("Hello"), assistant(text("Hi"), JUNE + 1)])
    device = Device(tmp_path)
    await device.open("s1")
    device.registry.forget_events("s1")
    restore = SessionChannel.restore

    async def half(channel: SessionChannel, events: Any) -> None:
        await restore(channel, events[:1])
        raise OSError("no space left")

    with monkeypatch.context() as patch:
        patch.setattr(SessionChannel, "restore", half)
        with pytest.raises(OSError, match="no space"):
            await device.open("s1")
    assert "s1" in device.hub.entries
    await device.open("s1")
    assert [event["text"] for event in await device.history("s1")] == ["Hello", "Hi"]


async def test_a_row_that_cannot_be_stored_costs_itself_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    transcript("s1", [user("Hello")])
    device = Device(tmp_path)
    opened: list[OpenedSession | None] = []

    async def with_an_odd_row(*args: Any) -> OpenedSession | None:
        found = await open_past(*args)
        assert found is not None
        odd = type(found.events[0])("notice", {"level": "info", "text": object()})
        opened.append(found)
        found.events[:0] = [odd]
        return found

    from rc_client.agents.registry import open_past

    monkeypatch.setattr("rc_client.sessions.past.open_past", with_an_odd_row)
    await device.open("s1")
    assert opened
    assert [event["kind"] for event in await device.history("s1")] == ["user_message"]


def test_reading_replaces_each_half_and_leaves_the_rest_alone() -> None:
    assert loads(r'{"a\ud83d": ["\ude00", {"b": "\ud83d\ude00"}], "n": 1}') == {
        "a\ufffd": ["\ufffd", {"b": "\U0001f600"}],
        "n": 1,
    }
    assert loads(b'"\xed\xa0\xbd"') == "\ufffd", "as three bytes, which is not UTF-8 either"
    assert whole("plain") == "plain"
    assert whole("\ud83d\ude00") == "\U0001f600"
    for unreadable in (b"", b"  \n", b"{", b"[1]", b"\xff", b"[" * 200_000, '{"a": 1'):
        assert as_object(unreadable) is None
