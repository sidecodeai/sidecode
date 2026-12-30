"""A81: Grok's older sessions, out of the folder it keeps for each."""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

from rc_client.agents.grok import cursor, past, runtime
from rc_client.agents.past import PastQuery, PastSession
from tests.helpers import event_validator
from tests.past_helpers import JUNE, MINUTE, Device, iso, written


def update(number: int, at: int, kind: str, **fields: Any) -> dict[str, Any]:
    meta = {"eventId": f"s-{number}", "agentTimestampMs": at, "promptId": "p1"}
    params = {"sessionId": "s", "update": {"sessionUpdate": kind, **fields}, "_meta": meta}
    return {"timestamp": at // 1000, "method": "session/update", "params": params}


def chunk(number: int, at: int, kind: str, words: str) -> dict[str, Any]:
    row = update(number, at, kind, content={"type": "text", "text": words})
    row["params"]["_meta"]["streamStartMs"] = JUNE + MINUTE
    return row


def folder(session_id: str, cwd: str = "/work/app") -> Path:
    return runtime.sessions_dir() / urllib.parse.quote(cwd, safe="") / session_id


def session(session_id: str, rows: list[dict[str, Any]], *, at: int = JUNE, **summary: Any) -> None:
    written(folder(session_id) / "updates.jsonl", rows, at)
    record = {"info": {"id": session_id, "cwd": "/work/app"}, "created_at": iso(JUNE), **summary}
    (folder(session_id) / "summary.json").write_text(json.dumps(record), encoding="utf-8")


HELLO = [chunk(1, JUNE, "user_message_chunk", "Say hello")]


def test_the_title_is_grok_s_or_the_person_s_or_the_first_message() -> None:
    session("a", HELLO, at=JUNE + 3, generated_title="A greeting")
    session("b", HELLO, at=JUNE + 2, generated_title="Mine", title_is_manual=True)
    session("c", HELLO, at=JUNE + 1)
    session("d", [update(1, JUNE, "hook_run_started")])
    assert past.page(PastQuery(limit=9)).sessions == [
        PastSession("a", "/work/app", "A greeting", JUNE + 3, JUNE),
        PastSession("b", "/work/app", "Mine", JUNE + 2, JUNE, named=True),
        PastSession("c", "/work/app", "Say hello", JUNE + 1, JUNE),
    ]


def test_a_subagent_s_session_is_left_out_by_what_its_parent_noted() -> None:
    session("parent", HELLO, generated_title="Parent")
    session("child", HELLO, generated_title="Child")
    session("other-child", HELLO, generated_title="Other child")
    written(folder("parent") / "subagents" / "child" / "meta.json", [{"status": "done"}], JUNE)
    noted = [{"child_session_id": "other-child"}]
    written(folder("parent") / "subagents" / "7" / "meta.json", noted, JUNE)
    assert [row.session_id for row in past.page(PastQuery(limit=9)).sessions] == ["parent"]
    assert past.open_session("child") is None


async def test_an_opened_session_has_whole_texts_and_the_mark_for_who_reads_on(
    tmp_path: Path,
) -> None:
    rows = [
        *HELLO,
        chunk(2, JUNE + MINUTE, "agent_message_chunk", "Hel"),
        chunk(3, JUNE + 2 * MINUTE, "agent_message_chunk", "lo."),
    ]
    session("s", rows, at=JUNE + MINUTE, current_model_id="grok-4.6", reasoning_effort="high")
    device = Device(tmp_path)
    opened = await device.open("s", "grok")
    assert (opened["model"], opened["effort"]) == ("grok-4.6", "high")
    events = await device.history("s")
    assert [(event["kind"], event["text"], event["ts"]) for event in events] == [
        ("user_message", "Say hello", JUNE),
        ("assistant_text", "Hello.", JUNE + MINUTE),
    ]
    for event in events:
        event_validator().validate(event)
    assert cursor.read(device.registry, "s") == 3
    size = (folder("s") / "updates.jsonl").stat().st_size
    assert device.registry.get_kv("mirror-offset:s") == str(size)
