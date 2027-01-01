"""A `/review`, which Codex runs in a turn of its own inside the one it was asked for in.

The review's turn begins, and has the work. What was found is the other turn's, and so is the end:
the review's own one is listed as interrupted, whatever came of it. The apps are shown one turn,
with the end the review had, over a change of the client too (A86).
"""

from __future__ import annotations

import pytest

from tests.codex_restart_helpers import TURN_KINDS, Client, CodexMachine, command
from tests.codex_restart_helpers import codex as codex
from tests.test_codex_daemon_sessions import THREAD, settle

# What the apps are shown of a review, from its beginning to its end.
WHOLE = [
    ("notice", "Review started"),
    ("turn_started", ""),
    ("tool_call", "git diff"),
    ("notice", "Review finished"),
    ("assistant_text", "No findings."),
    ("turn_completed", "completed"),
]


def shown(*clients: Client) -> list[tuple[str, str]]:
    """Each event that says something whole, by its kind and what it says, in their order."""
    kinds = ("notice", "user_message", "tool_call", "assistant_text", *TURN_KINDS)
    said = [event for client in clients for event in client.told(*kinds)]
    return [
        (each["kind"], each.get("text") or each.get("title") or each.get("stop_reason") or "")
        for each in said
        if each.get("done") is not False and each.get("status") != "running"
    ]


async def under_review(codex: CodexMachine) -> Client:
    """A client that hears a review begin and do its work."""
    client = await codex.client()
    await codex.thread.reviews("turn-2", asked_in="turn-1")
    await looks(codex)
    await settle(lambda: bool(client.told("tool_call")))
    return client


async def looks(codex: CodexMachine) -> None:
    """The work of a review."""
    await codex.thread.starts(command("call-1", "git diff"))
    await codex.thread.finishes("call-1", status="completed", exitCode=0)


async def test_a_review_is_one_turn_that_ends_as_it_did(codex: CodexMachine) -> None:
    client = await under_review(codex)
    await codex.thread.finds("No findings.")
    await settle(lambda: bool(client.endings()))
    assert shown(client) == WHOLE
    assert client.shown()["state"] == "idle"


async def test_a_review_can_be_stopped(codex: CodexMachine) -> None:
    client = await under_review(codex)
    await client.hub.stop({"session_id": THREAD})
    assert codex.daemon.sent("turn/interrupt") == [{"threadId": THREAD, "turnId": "turn-2"}]
    assert [reason for _, reason in client.endings()] == ["interrupted"]


async def test_the_end_of_a_review_that_was_not_heard_is_read(codex: CodexMachine) -> None:
    client = await under_review(codex)
    await codex.thread.ends_unheard()
    await settle(lambda: bool(client.endings()))
    assert [reason for _, reason in client.endings()] == ["completed"]


# ------------------------------------------------------ from client to client


async def test_a_review_ends_after_its_client(codex: CodexMachine) -> None:
    first = await under_review(codex)
    await first.stop()
    second = await codex.client()
    await second.caught_up()
    assert second.told(*TURN_KINDS) == []
    await codex.thread.finds("No findings.")
    await settle(lambda: bool(second.endings()))
    assert shown(first, second) == WHOLE


async def test_a_review_that_ended_meanwhile_ended_as_it_did(codex: CodexMachine) -> None:
    first = await under_review(codex)
    await first.stop()
    await codex.thread.finds("No findings.")
    second = await codex.client()
    await second.caught_up()
    assert shown(first, second) == WHOLE
    assert second.shown()["state"] == "idle"


@pytest.mark.parametrize("over", [False, True])
async def test_a_review_begun_meanwhile_is_told_from_its_beginning(
    codex: CodexMachine, over: bool
) -> None:
    """Nobody typed its brief, which is known by the word that a review has begun."""
    first = await codex.at_work()
    await first.stop()
    await codex.thread.ends()
    await codex.thread.reviews("turn-3", asked_in="turn-2")
    await looks(codex)
    if over:
        await codex.thread.finds("No findings.")
    second = await codex.client()
    await second.caught_up()
    if not over:
        assert second.shown()["state"] == "running"
        await codex.thread.finds("No findings.")
    await settle(lambda: len(second.endings()) == 2)
    assert shown(second)[0] == ("turn_completed", "completed")
    assert sorted(shown(second)[1:3]) == sorted(WHOLE[:2])
    assert shown(second)[3:] == WHOLE[2:]
