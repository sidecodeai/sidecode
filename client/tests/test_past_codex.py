"""A81: Codex's older sessions, from the shared daemon or from the rollouts on disk."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.codex import rollouts
from rc_client.agents.codex.daemon import past as in_daemon
from rc_client.agents.codex.errors import CodexError
from rc_client.errors import RcError
from rc_client.sessions.past import PastSessions
from tests.helpers import event_validator
from tests.past_helpers import JUNE, MINUTE, Device, infos, iso, written
from tests.test_codex_daemon_sessions import THREAD, Harness, harness, thread_row

__all__ = ["harness"]


def thread(number: int, at: int, **fields: Any) -> dict[str, Any]:
    """A row of the daemon's index; it counts seconds."""
    thread_id = f"01a08bde-23d6-7262-a563-{number:012d}"
    row = {"preview": f"Thread {number}", "updatedAt": at // 1000, "createdAt": JUNE // 1000}
    return thread_row(thread_id, **{**row, **fields})


class Index:
    """The daemon's two lists, a few rows to a page, whatever number it is asked for."""

    def __init__(self, listed: list[dict[str, Any]], archived: list[dict[str, Any]]) -> None:
        self.lists = {False: listed, True: archived}

    def __call__(self, method: str, params: dict[str, Any]) -> Any:
        if method != "thread/list" or "archived" not in params:
            return None
        rows = self.lists[params["archived"]]
        start = int(params.get("cursor") or 0)
        following = str(start + 2) if start + 2 < len(rows) else None
        return {"data": rows[start : start + 2], "nextCursor": following}


async def connected(harness: Harness, listed: Any = (), archived: Any = ()) -> PastSessions:
    harness.daemon.responder = Index(list(listed), list(archived))
    assert await harness.service.start("/bin/codex") is True
    harness.hub._agents = lambda: infos(path="/bin/codex")
    return PastSessions(harness.hub)


async def ask(past: PastSessions, **params: Any) -> dict[str, Any]:
    return await past.listing({"device_id": "dev-1", "agent": "codex", **params})


def titles(page: dict[str, Any]) -> list[str]:
    return [row["title"] for row in page["sessions"]]


# ----------------------------------------------------------------- the daemon


async def test_the_two_lists_of_the_daemon_come_as_one(harness: Harness) -> None:
    listed = [thread(number, JUNE + number * MINUTE) for number in (9, 7, 5, 3, 1)]
    archived = [thread(number, JUNE + number * MINUTE) for number in (8, 6, 2)]
    past = await connected(harness, listed, archived)

    seen: list[list[str]] = []
    cursor: dict[str, Any] = {}
    while True:
        page = await ask(past, limit=3, **cursor)
        seen.append([title.removeprefix("Thread ") for title in titles(page)])
        if "next" not in page:
            break
        cursor = {"cursor": page["next"]}
    assert seen == [["9", "8", "7"], ["6", "5", "3"], ["2", "1"]]


async def test_a_thread_s_name_goes_before_its_first_message(harness: Harness) -> None:
    rows = [
        thread(4, JUNE + 4 * MINUTE, name="Mine"),
        thread(3, JUNE + 3 * MINUTE, preview="/status"),
        thread(2, JUNE + 2 * MINUTE, originator="Codex Desktop"),
        thread(1, JUNE + 1 * MINUTE, source={"subagent": {"other": "guardian"}}),
        thread(0, JUNE, preview=""),
    ]
    page = await ask(await connected(harness, rows))
    assert titles(page) == ["Mine", ""], "others' threads, subagents' and empty ones are left out"
    assert page["sessions"][0]["created_at"] == JUNE


async def test_a_daemon_that_keeps_its_archived_threads_to_itself(harness: Harness) -> None:
    past = await connected(harness, [thread(1, JUNE)])
    index = harness.daemon.responder
    assert isinstance(index, Index)

    async def refuse(client: Any, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if params.get("archived"):
            raise CodexError("unknown field", -32602)
        answer: dict[str, Any] = index(method, params)
        return answer

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(in_daemon, "_ask", refuse)
        assert titles(await ask(past)) == ["Thread 1"]


def item(kind: str, item_id: str, at: int, **fields: Any) -> dict[str, Any]:
    return {
        "turnId": "turn-1",
        "completedAtMs": at,
        "item": {"type": kind, "id": item_id, **fields},
    }


async def test_an_opened_thread_is_read_and_not_resumed(harness: Harness) -> None:
    past = await connected(harness)
    said = [{"type": "text", "text": "Run the tests"}]
    entries = [
        item("userMessage", "u1", JUNE, content=said),
        item("agentMessage", "m1", JUNE + MINUTE, text="All green."),
    ]
    harness.daemon.replies["thread/read"] = {"thread": thread_row(name="The tests")}
    harness.daemon.replies["thread/items/list"] = {"data": entries[::-1]}
    harness.daemon.calls.clear()
    opening = {"device_id": "dev-1", "agent": "codex", "session_id": THREAD}
    session = (await past.open(opening))["session"]
    assert (session["title"], session["control"], session["state"]) == ("The tests", "none", "idle")
    assert (session["model"], session["effort"]) == ("gpt-5.4-codex", "medium")
    assert session["updated_at"] == 1788946241000

    events = (await harness.hub.history({"session_id": THREAD, "limit": 50}))["events"]
    assert [(event["kind"], event["text"], event["ts"]) for event in events] == [
        ("user_message", "Run the tests", JUNE),
        ("assistant_text", "All green.", JUNE + MINUTE),
    ]
    for event in events:
        event_validator().validate(event)
    asked = {method for method, _ in harness.daemon.calls if method.startswith(("thread", "turn"))}
    assert asked == {"thread/read", "thread/items/list"}


async def test_the_first_message_brings_only_what_came_after_the_opening(harness: Harness) -> None:
    """The first resume replays the thread's items; those it was opened with are no news.

    Said again they would all carry the time of the resume, and an old message with a terminal's
    `clientId` would read as a terminal that sits in the thread now.
    """
    past = await connected(harness)
    said = [{"type": "text", "text": "Run the tests"}]
    items: list[dict[str, Any]] = [
        {"type": "userMessage", "id": "u1", "content": said, "clientId": "a-tui"},
        {"type": "agentMessage", "id": "m1", "text": "All green."},
        {"type": "commandExecution", "id": "c1", "command": "sleep 9", "status": "inProgress"},
    ]
    row = thread_row()
    replies = harness.daemon.replies
    replies["thread/read"] = replies["thread/resume"] = {"thread": row}
    replies["thread/items/list"] = {"data": items[::-1]}
    replies["turn/start"] = {"turn": {"id": "turn-1"}}
    await past.open({"device_id": "dev-1", "agent": "codex", "session_id": THREAD})
    opened = (await harness.hub.history({"session_id": THREAD, "limit": 50}))["events"]
    assert [event["kind"] for event in opened] == ["user_message", "assistant_text", "tool_call"]

    items[2]["status"] = "completed"
    items.append({"type": "agentMessage", "id": "m2", "text": "Slept."})
    replies["thread/items/list"] = {"data": items[::-1]}
    harness.frames.clear()
    await harness.hub.send({"session_id": THREAD, "text": "More", "mode": "auto"})
    assert [event["text"] for event in harness.events("user_message")] == ["More"]
    assert [event["text"] for event in harness.events("assistant_text")] == ["Slept."]
    assert [event["status"] for event in harness.events("tool_call")] == ["succeeded"]
    assert harness.hub.entry(THREAD).session.control == "remote"
    kept = (await harness.hub.history({"session_id": THREAD, "limit": 50}))["events"]
    assert kept[:2] == opened[:2]


async def test_a_thread_the_daemon_does_not_page_through_is_read_whole(harness: Harness) -> None:
    past = await connected(harness)
    said = {"type": "agentMessage", "id": "m1", "text": "All green."}
    row = thread_row(turns=[{"id": "turn-1", "items": [said]}])
    harness.daemon.replies["thread/read"] = {"thread": row}
    harness.daemon.errors["thread/items/list"] = "thread is not loaded"
    await past.open({"device_id": "dev-1", "agent": "codex", "session_id": THREAD})
    events = (await harness.hub.history({"session_id": THREAD, "limit": 50}))["events"]
    assert [event["text"] for event in events] == ["All green."]


async def test_a_thread_the_daemon_does_not_have_is_not_found(harness: Harness) -> None:
    past = await connected(harness)
    harness.daemon.errors["thread/read"] = "thread not found"
    with pytest.raises(RcError) as refused:
        await past.open({"device_id": "dev-1", "agent": "codex", "session_id": THREAD})
    assert refused.value.code == "not_found"


# --------------------------------------------------------- the rollouts on disk


def spoken(item_id: str, kind: str, part: str, words: str, at: int) -> dict[str, Any]:
    said = {"type": kind, "id": item_id, "content": [{"type": part, "text": words}]}
    payload = {"type": "item_completed", "item": said}
    return {"type": "event_msg", "timestamp": iso(at), "payload": payload}


def rollout(root: Path, thread_id: str, words: str, at: int, by: str = "codex-tui") -> Path:
    stamp = datetime.fromtimestamp(JUNE / 1000, UTC).strftime("%Y-%m-%dT%H-%M-%S")
    path = root / "sessions" / "2026" / "06" / "01" / f"rollout-{stamp}-{thread_id}.jsonl"
    meta = {"id": thread_id, "cwd": "/work/app", "originator": by, "source": "vscode"}
    rows = [
        {"type": "session_meta", "timestamp": iso(JUNE), "payload": meta},
        spoken("u1", "UserMessage", "text", words, JUNE + MINUTE),
        spoken("m1", "AgentMessage", "Text", "Ok.", JUNE + 2 * MINUTE),
    ]
    return written(path, rows, at)


@pytest.fixture
def on_disk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Device:
    monkeypatch.setattr(rollouts, "SESSIONS_DIR", tmp_path / "sessions")
    return Device(tmp_path)


async def test_without_a_daemon_the_plain_rollouts_are_read(
    on_disk: Device, tmp_path: Path
) -> None:
    rollout(tmp_path, "t1", "Run the tests", JUNE + 3 * MINUTE)
    rollout(tmp_path, "t2", "Hello", JUNE, "Codex Desktop")
    page = await on_disk.page("codex")
    assert page["sessions"] == [
        {
            "session_id": "t1",
            "agent": "codex",
            "cwd": "/work/app",
            "title": "Run the tests",
            "updated_at": JUNE + 3 * MINUTE,
            "created_at": JUNE,
            "listed": False,
        }
    ]
    await on_disk.open("t1", "codex")
    events = await on_disk.history("t1")
    assert [(event["kind"], event["text"], event["ts"]) for event in events] == [
        ("user_message", "Run the tests", JUNE + MINUTE),
        ("assistant_text", "Ok.", JUNE + 2 * MINUTE),
    ]


async def test_a_daemon_that_came_between_two_pages_makes_the_app_begin_again(
    on_disk: Device, harness: Harness, tmp_path: Path
) -> None:
    rollout(tmp_path, "t1", "One", JUNE + MINUTE)
    rollout(tmp_path, "t2", "Two", JUNE)
    cursor = (await on_disk.page("codex", limit=1))["next"]
    past = await connected(harness)
    with pytest.raises(RcError) as refused:
        await ask(past, limit=1, cursor=cursor)
    assert refused.value.code == "agent_unavailable"
