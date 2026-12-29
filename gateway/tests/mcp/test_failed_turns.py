"""A71: what went wrong with a turn is told to a connected app as the agent's own words."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from rc_gateway.mcp.tools.transcript import MESSAGE_CHARS, conversation
from rc_gateway.state import GatewayState

from .computer import SESSION, computer
from .sdk import call, grant_token, mcp_client, running

WORDS = "API Error: 529 Overloaded"
ASKED = {"kind": "user_message", "block_id": "asked", "text": "Fix the build", "source": "remote"}
SAID = {"kind": "assistant_text", "block_id": "said", "text": "Looking at the log.", "done": True}
RAN = {
    "kind": "tool_call",
    "block_id": "ran",
    "tool": "Bash",
    "tool_kind": "shell",
    "title": "make",
    "status": "failed",
}
ERROR = {"kind": "error", "message": WORDS}
ENDED = {"kind": "turn_completed", "stop_reason": "error", "duration_ms": 900}


def as_sent(*events: dict[str, Any]) -> list[dict[str, Any]]:
    """The events as a device numbers and dates them."""
    return [
        {"seq": seq, "ts": 1788944400000 + seq * 1000, **event} for seq, event in enumerate(events)
    ]


def told(*events: dict[str, Any], count: int = 20) -> list[tuple[str, str]]:
    return [(item["role"], item["text"]) for item in conversation(as_sent(*events), count)]


@pytest.mark.parametrize("sent", [[ERROR, ENDED], [ERROR]], ids=["driven", "in-a-terminal"])
async def test_a_connected_app_reads_why_the_turn_failed(
    state: GatewayState, sent: list[dict[str, Any]]
) -> None:
    events = as_sent(ASKED, *sent)
    async with running(state) as app, computer(state) as device:
        device.answers["session.history"] = lambda _: {"events": events, "has_more": False}
        await device.publish(SESSION, state="running", last_seq=0)
        async with mcp_client(app, await grant_token(state)) as client:
            waiting = asyncio.create_task(
                call(client, "wait_for_session", session_id=SESSION, timeout_seconds=30)
            )
            await asyncio.sleep(0.3)
            await device.publish(SESSION, state="idle", last_seq=len(sent))
            waited = (await asyncio.wait_for(waiting, timeout=10)).structured_content
            read = (await call(client, "get_session", session_id=SESSION)).structured_content
    assert waited["changed"] is True
    for view in (waited, read):
        assert view["untrusted"]["messages"] == [
            {"role": "user", "text": "Fix the build", "time": "2026-09-09T09:00:00Z"},
            {"role": "agent", "text": WORDS, "time": "2026-09-09T09:00:01Z"},
        ]


@pytest.mark.parametrize("why", [[], [{**ERROR, "message": " \n"}], [{"kind": "error"}]])
def test_a_turn_that_failed_without_a_word_on_why_adds_none(why: list[dict[str, Any]]) -> None:
    """The session's state says that it ended, and nothing is put into the agent's mouth."""
    assert told(ASKED, SAID, *why, ENDED) == [
        ("user", "Fix the build"),
        ("agent", "Looking at the log."),
    ]


def test_an_item_is_the_persons_the_agents_or_a_tools_and_no_other() -> None:
    again = {**ASKED, "block_id": "again", "text": "Try again"}
    assert told(ASKED, SAID, RAN, ERROR, ENDED, again, ERROR, ENDED) == [
        ("user", "Fix the build"),
        ("agent", "Looking at the log."),
        ("tool", "Bash: make (failed)"),
        ("agent", WORDS),
        ("user", "Try again"),
        ("agent", WORDS),
    ]


@pytest.mark.parametrize(
    "sent",
    [[{**SAID, "text": WORDS}, ERROR, ENDED], [ERROR, ERROR, ENDED]],
    ids=["as-the-reply-too", "twice"],
)
def test_a_failure_an_older_computer_sent_twice_is_told_once(sent: list[dict[str, Any]]) -> None:
    """Its history keeps both after an update."""
    assert told(ASKED, *sent) == [("user", "Fix the build"), ("agent", WORDS)]


def test_the_words_of_a_failure_are_cleaned_and_cut_like_any_other() -> None:
    [(role, text)] = told({**ERROR, "message": "\x1b[31mline one\x07\nline two" + "x" * 9000})
    assert role == "agent"
    assert text.startswith("[31mline one\nline two")
    assert len(text) == MESSAGE_CHARS and text.endswith("…")


def test_a_message_the_agent_never_took_is_told_in_its_place() -> None:
    lost = 'The terminal did not take "Fix the build" as a message after 4 tries; send it again.'
    assert told(ASKED, {**ERROR, "block_id": "asked", "message": lost}) == [("agent", lost)]
