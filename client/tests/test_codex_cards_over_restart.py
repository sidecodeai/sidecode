"""What Codex asks a person stays on their phone while the client is replaced (A86).

Codex waits for the answer all the while, and asks the next client again as soon as that resumes the
thread. The card the apps have is the one that is answered, and a card that nobody waits with any
more is over.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from rc_client.agents.codex.daemon import approvals, rpc
from rc_client.agents.codex.daemon import session as session_module
from rc_client.agents.codex.daemon.dialogs import QUESTION_METHOD
from rc_client.errors import RcError
from rc_client.ids import block_uuid
from tests.codex_restart_helpers import (
    CLOSING,
    TURN_KINDS,
    Client,
    CodexMachine,
    command,
    leave_to_run,
)
from tests.codex_restart_helpers import codex as codex
from tests.test_codex_daemon_sessions import THREAD, settle

QUESTION = {
    "itemId": "ask-1",
    "questions": [
        {
            "id": "q-1",
            "header": "Branch",
            "question": "Which branch?",
            "options": [
                {"label": "main", "description": "The default"},
                {"label": "next", "description": "The one to come"},
            ],
        }
    ],
}


CHANGE = {
    "path": "/repo/a.py",
    "kind": {"type": "update", "move_path": None},
    "diff": "@@ -1 +1 @@\n-a\n+b\n",
}


async def asked(codex: CodexMachine, *items: str) -> tuple[Client, list[dict[str, Any]]]:
    """A turn that waits for leave to run a command, for each of these items."""
    first = await codex.at_work()
    cards = []
    for number, item_id in enumerate(items, start=1):
        await codex.thread.starts(command(item_id, f"git commit {number}"))
        await codex.thread.asks(number, *leave_to_run(item_id, f"git commit {number}"))
        cards.append(await first.card(number))
    await settle(lambda: first.shown()["state"] == "needs_approval")
    return first, cards


async def replaced(codex: CodexMachine, first: Client) -> Client:
    await first.stop()
    second = await codex.client()
    await second.caught_up()
    return second


def decided(client: Client) -> list[tuple[str, str]]:
    return [(each["block_id"], each["status"]) for each in client.told("approval", "question")]


async def test_a_card_is_the_same_one_after_the_restart(codex: CodexMachine) -> None:
    first, (card,) = await asked(codex, "call-1")
    second = await replaced(codex, first)
    assert first.told("approval") == [card]
    assert second.shown()["state"] == "needs_approval"
    assert second.told("approval", "status") == []

    await second.allow(card)
    assert await codex.thread.hears() == {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"decision": "accept"},
    }
    await settle(lambda: second.shown()["state"] == "running")
    assert decided(second) == [(card["block_id"], "resolved")]


async def test_a_question_is_answered_after_the_restart(codex: CodexMachine) -> None:
    first = await codex.at_work()
    await codex.thread.asks(1, QUESTION_METHOD, QUESTION)
    card = await first.card()
    second = await replaced(codex, first)
    assert second.shown()["state"] == "needs_input"
    (question,) = card["questions"]
    answers = {question["id"]: [question["options"][1]["id"]]}
    params = {"session_id": THREAD, "request_id": card["request_id"], "answers": answers}
    await second.hub.answer(params)
    assert (await codex.thread.hears())["result"] == {"answers": {"q-1": {"answers": ["next"]}}}
    await settle(lambda: decided(second) == [(card["block_id"], "resolved")])


async def test_codex_may_take_a_moment_to_ask_again(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session_module, "ASKED_AGAIN", 5.0)
    first, (card,) = await asked(codex, "call-1")
    await first.stop()
    codex.thread.asks_at_once = False
    second = await codex.client()
    await settle(lambda: not second.runner.behind)
    await codex.thread.asks_again(1)
    await second.caught_up()
    assert decided(second) == []
    await second.allow(card)
    assert (await codex.thread.hears())["result"] == {"decision": "accept"}


async def test_a_card_answered_in_the_terminal_meanwhile_is_over(codex: CodexMachine) -> None:
    first, (card,) = await asked(codex, "call-1")
    await first.stop()
    await codex.thread.is_answered_elsewhere(1)
    second = await codex.client()
    await second.caught_up()
    assert decided(second) == [(card["block_id"], "expired")]
    assert second.shown()["state"] == "running"
    with pytest.raises(RcError, match="no longer pending"):
        await second.allow(card)


async def test_a_session_waits_for_the_card_that_is_left(codex: CodexMachine) -> None:
    first, (gone, left) = await asked(codex, "call-1", "call-2")
    await first.stop()
    await codex.thread.is_answered_elsewhere(1)
    second = await codex.client()
    await second.caught_up()
    assert decided(second) == [(gone["block_id"], "expired")]
    assert second.told("status") == []
    assert second.shown()["state"] == "needs_approval"
    await second.allow(left)
    assert (await codex.thread.hears())["id"] == 2
    await settle(lambda: second.shown()["state"] == "running")


async def test_an_answer_does_not_wait_for_codex_to_ask_again(codex: CodexMachine) -> None:
    first, (card,) = await asked(codex, "call-1")
    await first.stop()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    await second.allow(card)
    assert codex.daemon.answers.empty() and second.runner.behind
    del codex.daemon.errors["thread/resume"]
    assert (await codex.thread.hears())["result"] == {"decision": "accept"}
    await second.caught_up()
    assert decided(second) == [(card["block_id"], "resolved")]
    assert second.shown()["state"] == "running"


async def test_an_answer_given_as_the_client_stops_is_given_once(codex: CodexMachine) -> None:
    first, (card,) = await asked(codex, "call-1")
    await first.allow(card)
    await first.stop()
    assert (await codex.thread.hears())["result"] == {"decision": "accept"}
    assert decided(first)[-1] == (card["block_id"], "resolved")
    second = await codex.client()
    await second.caught_up()
    assert decided(second) == [] and codex.daemon.answers.empty()
    assert second.shown()["state"] == "running"


async def test_an_answer_codex_has_not_got_goes_to_the_client_after_that(
    codex: CodexMachine,
) -> None:
    first, (card,) = await asked(codex, "call-1")
    await first.stop()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    await second.allow(card)
    await second.stop()
    assert decided(second) == [], "nobody has heard it yet"
    del codex.daemon.errors["thread/resume"]
    third = await codex.client()
    assert (await codex.thread.hears())["result"] == {"decision": "accept"}
    await settle(lambda: decided(third) == [(card["block_id"], "resolved")])


async def test_a_card_goes_with_the_turn_that_ended_meanwhile(codex: CodexMachine) -> None:
    first, (card,) = await asked(codex, "call-1")
    turn = first.shown()["turn"]
    await first.stop()
    codex.thread.asking.clear()
    await codex.thread.ends("interrupted")
    second = await codex.client()
    await second.caught_up()
    assert second.endings() == [(turn["turn_id"], "interrupted")]
    assert decided(second) == [(card["block_id"], "expired")]
    assert second.shown()["state"] == "idle"


async def test_a_new_card_stands_below_what_was_said_before_it(codex: CodexMachine) -> None:
    first = await codex.at_work()
    await first.stop()
    await codex.thread.says("text-1", "I commit this.")
    await codex.thread.starts(command("call-1", "git commit"))
    await codex.thread.asks(1, *leave_to_run("call-1", "git commit"))
    second = await codex.client()
    await second.card()
    told = [each["block_id"] for each in second.told("assistant_text", "tool_call", "approval")]
    assert told[:2] == [block_uuid("text-1"), block_uuid("call-1")]
    assert second.shown()["state"] == "needs_approval"
    await second.caught_up()
    assert len(second.told("approval")) == 1
    assert second.shown()["state"] == "needs_approval"


async def test_a_new_card_answered_in_the_terminal_at_once_is_decided(codex: CodexMachine) -> None:
    """Both while the thread is joined, in which the card waits for what was said before it."""

    async def meanwhile() -> None:
        await codex.thread.asks(1, *leave_to_run("call-1", "git commit"))
        await codex.thread.is_answered_elsewhere(1)

    first = await codex.at_work()
    await first.stop()
    codex.daemon.then["thread/resume"] = meanwhile
    second = await codex.client()
    await second.caught_up()
    await settle(lambda: [status for _, status in decided(second)] == ["pending", "resolved"])
    assert second.told("approval")[-1]["decision"] == {"option_id": "elsewhere", "by": "terminal"}
    assert second.shown()["state"] == "running"


@pytest.mark.parametrize("others", [0, 3, 10])
async def test_a_patch_asked_about_as_the_thread_is_joined_shows_its_diff(
    codex: CodexMachine, others: int
) -> None:
    """The patch itself came right before, behind Codex's last answer and behind other items."""
    thread = codex.thread

    async def goes_on() -> None:
        for number in range(others):
            await thread.starts(command(f"call-{number}", f"run {number}"))
        await thread.starts({"type": "fileChange", "id": "patch-1", "changes": [CHANGE]})
        await thread.asks(7, approvals.FILE_CHANGE_METHOD, {"itemId": "patch-1"})

    first = await codex.at_work()
    await thread.starts(command("call-a", "make"))
    await thread.starts(command("call-b", "make test"))
    await settle(lambda: len(first.told("tool_call")) == 2)
    await first.stop()
    codex.daemon.then["thread/items/list"] = goes_on
    second = await codex.client()
    assert (await second.card())["diff"]["patch"] == CHANGE["diff"]


@pytest.mark.parametrize("moment", range(12))
async def test_a_card_answered_in_the_terminal_as_the_thread_is_joined_is_decided(
    codex: CodexMachine, moment: int
) -> None:
    """Whichever moment of it that is, the card is not left open."""
    thread = codex.thread

    async def is_answered() -> None:
        for _ in range(moment):
            await asyncio.sleep(0)
        await thread.is_answered_elsewhere(7)

    first = await codex.at_work()
    await first.stop()
    await thread.starts(command("call-1", "git commit"))
    await thread.asks(7, *leave_to_run("call-1", "git commit"))
    codex.daemon.then["thread/items/list"] = is_answered
    second = await codex.client()
    await settle(lambda: [status for _, status in decided(second)] == ["pending", "resolved"])


async def test_a_card_is_over_where_codex_ends_with_the_client(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An app-server the client's own service runs goes down with it, and its turn too."""
    monkeypatch.setattr(rpc, "goes_on_without_us", lambda connection: False)
    first, (card,) = await asked(codex, "call-1")
    await first.stop()
    assert decided(first)[-1] == (card["block_id"], "expired")
    assert codex.daemon.answers.empty(), "nobody has decided anything"
    second = codex.next_client()
    await second.load()
    assert second.hub.entry(THREAD).carried is None
    assert second.said["state"] == "idle"
    assert second.told(*TURN_KINDS) == []
