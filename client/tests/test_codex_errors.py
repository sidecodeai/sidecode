"""A Codex failure is one `error` in Codex's own words, and a retry is none.

The app-server says `error {error: {message, …}, willRetry, turnId}`, and the
`turn/completed` of the turn that failure ended carries the same `error` again:
the shapes here are those of its published types. With `willRetry` the server
is trying again by itself, and the turn is still running.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.base import Emit
from rc_client.agents.codex.rpc import CodexAppServer
from rc_client.agents.codex.translate import CodexTranslator
from tests.test_app_defects import build_codex_runner
from tests.test_codex_daemon_lifecycle import completed_read, parent_started
from tests.test_codex_daemon_sessions import THREAD, Harness, settle
from tests.test_codex_daemon_sessions import harness as harness

LOST = "stream disconnected before completion: error sending request"
LIMIT = "You've hit your usage limit. Try again at 6:30 PM."
# What a failure is called that came without a word about itself.
UNNAMED = "codex error"


def problem(message: str | None) -> dict[str, Any]:
    return {"message": message, "codexErrorInfo": "other", "additionalDetails": None}


def failure(message: str | None, *, retries: bool = False, turn: str = "turn-1") -> dict[str, Any]:
    """The params of an `error` notification."""
    return {"error": problem(message), "willRetry": retries, "threadId": THREAD, "turnId": turn}


def failed(message: str | None, turn: str = "turn-1") -> dict[str, Any]:
    """The params of the `turn/completed` of a turn that failed."""
    return {"threadId": THREAD, "turn": {"id": turn, "status": "failed", "error": problem(message)}}


def words(emits: list[Emit]) -> list[str]:
    return [str(emit.fields["message"]) for emit in emits if emit.kind == "error"]


# ------------------------------------------------------------ the translation


@pytest.mark.parametrize("retries", ["willRetry", "will_retry"])
def test_a_failure_the_server_retries_is_none(retries: str) -> None:
    translator = CodexTranslator()
    assert translator.notification("error", {"error": problem(LOST), retries: True}) == []
    # Nothing was said, so the turn it does end in the end still says why.
    assert words(translator.notification("turn/completed", failed(LOST))) == [LOST]


def test_a_failure_has_its_own_words_and_the_end_of_its_turn_does_not_repeat_them() -> None:
    translator = CodexTranslator()
    assert words(translator.notification("error", failure(LIMIT))) == [LIMIT]
    [end] = translator.notification("turn/completed", failed(LIMIT))
    assert (end.kind, end.fields["stop_reason"]) == ("turn_completed", "error")


def test_the_end_of_a_turn_says_a_reason_that_was_not_the_last_one_said() -> None:
    translator = CodexTranslator()
    translator.notification("error", failure(LOST))
    assert words(translator.notification("turn/completed", failed(LIMIT))) == [LIMIT]


def test_the_next_turn_may_fail_in_the_same_words() -> None:
    translator = CodexTranslator()
    translator.notification("error", failure(LIMIT))
    translator.notification("turn/completed", failed(LIMIT))
    assert words(translator.notification("turn/completed", failed(LIMIT, "turn-2"))) == [LIMIT]
    # Nor does a failure whose turn was never seen to end speak for a later one.
    translator.notification("error", failure(LIMIT, turn="turn-3"))
    assert words(translator.notification("turn/completed", failed(LIMIT, "turn-4"))) == [LIMIT]


@pytest.mark.parametrize("params", [failure(None), failure(""), {"willRetry": False}, {}])
def test_a_failure_without_words_is_named_and_leaves_the_words_to_its_turn(
    params: dict[str, Any],
) -> None:
    translator = CodexTranslator()
    assert words(translator.notification("error", params)) == [UNNAMED]
    assert words(translator.notification("turn/completed", failed(LIMIT))) == [LIMIT]


def test_a_failure_as_long_as_a_page_is_cut_and_still_said_once() -> None:
    page = "a very long reason " * 200
    translator = CodexTranslator()
    assert words(translator.notification("error", failure(page))) == [page[:2000]]
    assert words(translator.notification("turn/completed", failed(page))) == []


# -------------------------------------------- an app-server of the device's own


async def play(runner: Any, *notes: tuple[str, dict[str, Any]]) -> None:
    """Hand the runner notifications as its app-server's reader does, each in its own task."""
    server = CodexAppServer("/bin/codex", on_notification=runner._on_notification)
    for method, params in notes:
        server._handle({"method": method, "params": params})
    await asyncio.gather(*server._tasks)


async def test_a_private_app_server_tells_a_failure_once_and_before_its_turn_ends(
    tmp_path: Path,
) -> None:
    frames: list[dict[str, Any]] = []
    runner = build_codex_runner(tmp_path, frames)

    async def slow_link(frame: dict[str, Any]) -> None:
        await asyncio.sleep(0)
        frames.append(frame)

    runner.channel._publish = slow_link
    await play(runner, ("error", failure(LOST, retries=True)))
    assert frames == []
    assert runner.busy

    await play(runner, ("error", failure(LIMIT)), ("turn/completed", failed(LIMIT)))
    events = [frame["event"] for frame in frames if frame["type"] == "session.event"]
    told = [
        (event["kind"], event.get("message") or event.get("stop_reason"))
        for event in events
        if event["kind"] in {"error", "turn_completed"}
    ]
    assert told == [("error", LIMIT), ("turn_completed", "error")]
    assert not runner.busy
    runner.channel.registry.close()


# ------------------------------------------------------------ the shared daemon


async def test_the_shared_daemon_leaves_a_turn_running_while_it_retries(harness: Harness) -> None:
    await parent_started(harness)
    await harness.daemon.notify("error", failure(LOST, retries=True, turn="parent-turn"))
    item = {"id": "a1", "type": "agentMessage", "text": "Still going."}
    await harness.daemon.notify(
        "item/completed", {"threadId": THREAD, "turnId": "parent-turn", "item": item}
    )
    await settle(lambda: harness.events("assistant_text") != [])
    assert harness.events("error") == []
    assert harness.hub.entry(THREAD).session.state == "running"


async def test_the_shared_daemon_tells_a_failure_once(harness: Harness) -> None:
    await parent_started(harness)
    await harness.daemon.notify("error", failure(LIMIT, turn="parent-turn"))
    await harness.daemon.notify("turn/completed", failed(LIMIT, "parent-turn"))
    await settle(lambda: harness.hub.entry(THREAD).session.state == "idle")
    assert [event["message"] for event in harness.events("error")] == [LIMIT]
    assert [event["stop_reason"] for event in harness.events("turn_completed")] == ["error"]


async def test_a_completion_that_was_lost_and_read_back_repeats_nothing(harness: Harness) -> None:
    await parent_started(harness)
    completed_read(harness, status="failed", error=problem(LIMIT))
    await harness.daemon.notify("error", failure(LIMIT, turn="parent-turn"))
    await harness.daemon.notify(
        "thread/status/changed", {"threadId": THREAD, "status": {"type": "idle"}}
    )
    await settle(lambda: harness.hub.entry(THREAD).session.state == "idle")
    assert [event["message"] for event in harness.events("error")] == [LIMIT]
    assert [event["stop_reason"] for event in harness.events("turn_completed")] == ["error"]
