"""How a client comes back to the threads the last one followed (A86).

Codex may not let it in at once, may have put the thread away for good, and goes on talking while it
is joined. None of that is told twice or lost, and a client that stops before it is there leaves the
next one all it was left itself.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from rc_client.agents.codex.daemon import joining, missed, rpc
from rc_client.agents.codex.daemon import service as service_module
from rc_client.agents.codex.daemon import session as session_module
from rc_client.agents.codex.daemon.session import CodexDaemonSession
from rc_client.ids import block_uuid
from rc_client.sessions import hub as hub_module
from tests.codex_restart_helpers import (
    CLOSING,
    TURN_KINDS,
    Client,
    CodexMachine,
    command,
    leave_to_run,
    message,
)
from tests.codex_restart_helpers import codex as codex
from tests.test_codex_daemon_sessions import THREAD, settle


async def test_a_thread_that_is_being_put_away_is_asked_for_again(codex: CodexMachine) -> None:
    first = await codex.at_work()
    await first.stop()
    asked = len(codex.daemon.sent("thread/resume"))
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    await settle(lambda: len(codex.daemon.sent("thread/resume")) >= asked + 3)
    assert second.runner.behind
    assert second.told("status", *TURN_KINDS) == []
    del codex.daemon.errors["thread/resume"]
    await second.caught_up()
    await codex.thread.says("text-1", "I am still here.")
    await settle(lambda: bool(second.told("assistant_text")))


async def test_an_archived_thread_is_let_go_of(codex: CodexMachine) -> None:
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await codex.thread.asks(1, *leave_to_run("call-1", "git commit"))
    card = await first.card()
    await first.stop()
    await codex.thread.is_archived()
    second = await codex.client()
    await settle(lambda: bool(second.endings()))
    assert second.endings() == [(turn["turn_id"], "stopped")]
    (over,) = second.told("approval")
    assert (over["block_id"], over["status"]) == (card["block_id"], "expired")
    entry = second.hub.entry(THREAD)
    assert entry.runner is None and entry.carried is None
    assert second.shown()["state"] == "idle"
    assert codex.daemon.sent("thread/unarchive") == [], "nobody has asked for it"
    await second.service.refresh()
    assert THREAD in second.hub.entries, "the index does not have it, which is no deletion"


async def test_one_from_a_terminal_is_nobodys_once_it_is_let_go_of(codex: CodexMachine) -> None:
    """The hub watches over no session that has its runner, so the service has to hand it back."""
    first = await codex.in_a_terminal()
    before = first.shown()
    assert before["control"] == "shared"
    await first.stop()
    await codex.thread.is_archived()
    second = await codex.client()
    await settle(lambda: bool(second.told("meta")))
    assert [each["control"] for each in second.told("meta")] == ["none"]
    assert second.shown()["control"] == "none"
    assert second.endings() == [(before["turn"]["turn_id"], "stopped")]


async def test_one_archived_while_it_is_asked_for_is_let_go_of_too(codex: CodexMachine) -> None:
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await first.stop()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    await codex.thread.is_archived()
    await settle(lambda: second.endings() == [(turn["turn_id"], "stopped")])


async def test_one_that_cannot_be_taken_up_stands_in_no_others_way(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cannot(self: CodexDaemonSession, carried: dict[str, Any]) -> None:
        raise ValueError("no such thing")

    first = await codex.at_work()
    await first.stop()
    monkeypatch.setattr(CodexDaemonSession, "take_up", cannot)
    second = await codex.client()
    assert second.service.ready and "t-other" in second.hub.entries
    assert second.hub.entry(THREAD).carried is not None


async def test_a_thread_nobody_is_let_into_is_given_up(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(joining, "JOIN_WITHIN", 0.1)
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await first.stop()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    await settle(lambda: second.endings() == [(turn["turn_id"], "stopped")])


async def test_a_connection_lost_on_the_way_is_made_again(codex: CodexMachine) -> None:
    first = await codex.at_work()
    await first.stop()
    asked = len(codex.daemon.sent("thread/resume"))
    codex.daemon.then["thread/turns/list"] = codex.daemon.drop
    second = await codex.client()
    await second.caught_up()
    assert codex.daemon.connections == 3
    assert len(codex.daemon.sent("thread/resume")) == asked + 2, "once by each connection"
    assert second.endings() == []
    await codex.thread.ends()
    await settle(lambda: len(second.endings()) == 1)


async def test_a_connection_made_anew_between_two_questions_is_joined_on_too(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Codex tells only the connection that has resumed a thread what goes on there."""
    monkeypatch.setattr(rpc, "RECONNECT_MIN", 0.01)
    monkeypatch.setattr(missed, "ASK_AGAIN", (0.3, 0.3))
    listing = "thread/turns/list"
    first = await codex.at_work()
    await first.stop()
    codex.daemon.errors[listing] = "failed to read the rollout"
    second = await codex.client()
    await settle(lambda: bool(codex.daemon.sent(listing)))
    del codex.daemon.errors[listing]
    await codex.daemon.drop()
    await settle(lambda: codex.daemon.connections == 3)
    await second.caught_up()
    await codex.thread.says("text-1", "I am still here.")
    await settle(lambda: bool(second.told("assistant_text")))


async def test_a_session_that_is_closed_is_not_joined_any_more(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One an app began is archived in Codex with that, and stays in the Archive of the apps."""
    monkeypatch.setattr(joining, "WAIT_LAST", 0.02)
    monkeypatch.setattr(hub_module, "CLOSE_TIMEOUT", 0.05)
    monkeypatch.setattr(session_module, "CLOSE_DRAIN_TIMEOUT", 0.05)
    first = await codex.at_work()
    first.hub.entry(THREAD).session.origin = "remote"
    await first.hub.entry(THREAD).channel.publish_summary()
    await first.stop()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    codex.daemon.then["thread/archive"] = codex.thread.is_archived
    await second.hub.archive({"session_id": THREAD, "archived": True})
    leaving = second.hub.entry(THREAD).leaving
    assert leaving is not None
    await leaving
    assert len(codex.daemon.sent("thread/archive")) == 1
    asked = len(codex.daemon.sent("thread/resume"))
    await asyncio.sleep(0.1)
    assert len(codex.daemon.sent("thread/resume")) == asked
    await second.service.refresh()
    assert second.shown()["archived"] and second.shown()["state"] == "stopped"


async def test_what_codex_asks_of_a_closed_session_is_not_shown(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A card that waits for its thread to be joined would come up in the Archive."""
    monkeypatch.setattr(hub_module, "CLOSE_TIMEOUT", 0.05)
    monkeypatch.setattr(session_module, "CLOSE_DRAIN_TIMEOUT", 0.05)
    first = await codex.at_work()
    await first.stop()
    await codex.thread.asks(1, *leave_to_run("call-1", "git commit"))
    codex.daemon.silent.add("thread/turns/list")
    second = await codex.client()
    await settle(lambda: bool(codex.daemon.sent("thread/turns/list")))
    await second.hub.archive({"session_id": THREAD, "archived": True})
    leaving = second.hub.entry(THREAD).leaving
    assert leaving is not None
    await leaving
    connection = second.service._client
    assert connection is not None
    await settle(lambda: not connection.handling)
    assert second.told("approval") == []
    assert codex.daemon.answers.empty(), "it is not this client's to answer"


async def test_a_client_that_stops_joins_no_thread(codex: CodexMachine) -> None:
    first = await codex.at_work()
    await first.stop()
    codex.daemon.silent.add("thread/resume")
    second = await codex.client()
    joining = second.runner.joining
    assert joining is not None
    second.hub.begin_close()
    await second.service.quiesce()
    assert joining.done() and second.runner.behind


async def test_a_client_that_stops_dials_no_more(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rpc, "RECONNECT_MIN", 0.05)
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await codex.daemon.drop()
    first.hub.begin_close()
    await first.service.quiesce()
    await asyncio.sleep(0.15)
    assert codex.daemon.connections == 1
    await first.stop()
    second = await codex.client()
    await second.caught_up()
    assert second.shown()["turn"] == turn


async def test_a_client_that_was_not_let_in_leaves_what_it_was_left(codex: CodexMachine) -> None:
    thread = codex.thread
    first = await codex.at_work()
    await thread.starts(message("text-1"))
    await thread.writes("text-1", "One. ")
    await settle(lambda: first.words() == "One. ")
    await thread.starts(command("call-1", "git commit"))
    await thread.asks(1, *leave_to_run("call-1", "git commit"))
    card = await first.card()
    await first.send("m-2", "then the docs", mode="queue")
    before = first.shown()
    await first.stop()

    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    assert second.runner.behind
    assert await second.send("m-3", "and say so") == {"accepted": "steered"}
    await second.stop()
    assert second.told("status", "approval", "user_message", *TURN_KINDS) == []
    assert second.runner._heard_until == first.runner._heard_until
    await thread.writes("text-1", "Two.")
    del codex.daemon.errors["thread/resume"]

    third = await codex.client()
    await third.caught_up()
    for same in ("state", "turn", "control", "queued"):
        assert third.said[same] == before[same], same
    await third.allow(card)
    assert (await thread.hears())["result"] == {"decision": "accept"}
    await settle(lambda: third.words() == "Two.")
    await thread.reads("and say so")
    await settle(lambda: bool(third.told("user_message")))
    assert third.told("user_message")[0]["block_id"] == block_uuid("m-3")


async def test_what_codex_says_to_a_client_that_stops_is_told_by_the_next(
    codex: CodexMachine,
) -> None:
    thread = codex.thread
    first = await codex.at_work()
    await thread.starts(message("text-1"))
    await thread.writes("text-1", "One. ")
    await settle(lambda: first.words() == "One. ")
    first.hub.begin_close()
    await first.service.quiesce()
    said = len(first.frames)
    await thread.writes("text-1", "Two. ")
    await thread.says("text-2", "And this.")
    await thread.asks(1, *leave_to_run("call-1", "git commit"))
    await asyncio.sleep(0.15)
    assert first.frames[said:] == []
    await first.stop()

    second = await codex.client()
    await second.card()
    await settle(lambda: second.words() == "Two. ")
    whole = [each for each in second.told("assistant_text") if each["done"]]
    assert [each["text"] for each in whole] == ["And this."]
    assert len(second.told("approval")) == 1


async def test_what_codex_has_said_is_told_before_the_client_goes(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def takes_a_while(limit: Any) -> None:
        await asyncio.sleep(0.1)

    first = await codex.at_work()
    monkeypatch.setattr(first.runner, "_limit_windows", takes_a_while)
    await codex.thread.ends()
    await settle(lambda: first.runner._turn_id is None)
    assert first.endings() == []
    await first.stop()
    assert len(first.endings()) == 1
    second = await codex.client()
    assert second.told("status", *TURN_KINDS) == []


async def test_an_end_that_was_cut_off_is_told_by_the_next(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A client that stops does not wait for the quota it was asking Codex about."""
    monkeypatch.setattr(service_module, "REST_WITHIN", 0.1)
    first = await codex.at_work()
    turn = first.shown()["turn"]
    codex.daemon.silent.add("account/rateLimits/read")
    await codex.thread.ends("failed", "You've hit your usage limit.", "usageLimitExceeded")
    await codex.daemon.wait_for_call("account/rateLimits/read")
    await first.stop()
    assert first.endings() == [] and first.runner._turn_id is None

    codex.daemon.silent.clear()
    second = await codex.client()
    await second.caught_up()
    (ended,) = second.told("turn_completed")
    assert (ended["turn_id"], ended["stop_reason"]) == (turn["turn_id"], "error")
    assert "limit" in ended
    assert len(first.told("error") + second.told("error")) == 1


# ------------------------------------------------- what happens while it is joined


async def test_what_the_listings_have_is_not_told_again_by_the_stream(codex: CodexMachine) -> None:
    """The turn ends and another runs to its end before Codex is asked what there was."""
    thread = codex.thread

    async def meanwhile() -> None:
        await thread.says("text-1", "That was the first.")
        await thread.ends()
        await thread.begins("turn-2")
        await thread.says("text-2", "That was the second.")
        await thread.ends()

    first = await codex.at_work()
    await first.stop()
    codex.daemon.then["thread/resume"] = meanwhile
    second = await codex.client()
    await second.caught_up()
    await asyncio.sleep(0.15)
    assert [each["kind"] for each in second.told("assistant_text", *TURN_KINDS)] == [
        *("assistant_text", "turn_completed", "turn_started", "assistant_text", "turn_completed"),
    ]
    texts = [(each["block_id"], each["done"]) for each in second.told("assistant_text")]
    assert texts == [(block_uuid("text-1"), True), (block_uuid("text-2"), True)]
    assert second.shown()["state"] == "idle"


async def test_a_turn_that_begins_between_the_listings_is_told_by_the_stream(
    codex: CodexMachine,
) -> None:
    thread = codex.thread

    async def meanwhile() -> None:
        await thread.ends()
        await thread.begins("turn-2")
        await thread.says("text-2", "That is the second.")

    first = await codex.at_work()
    turn = first.shown()["turn"]
    await first.stop()
    codex.daemon.then["thread/turns/list"] = meanwhile
    second = await codex.client()
    await settle(lambda: bool([e for e in second.told("assistant_text") if e["done"]]))
    await second.caught_up()
    kinds = [each["kind"] for each in second.told("assistant_text", *TURN_KINDS)]
    assert kinds[:2] == ["turn_completed", "turn_started"]
    assert second.endings() == [(turn["turn_id"], "completed")]
    assert second.shown()["state"] == "running"
    texts = [each for each in second.told("assistant_text") if each["done"]]
    assert len(texts) == 1


async def test_what_ends_behind_the_listings_ends(codex: CodexMachine) -> None:
    thread = codex.thread

    async def meanwhile() -> None:
        await thread.finishes("call-1", status="completed", exitCode=0)
        await thread.ends()

    first = await codex.at_work()
    await thread.starts(command("call-1", "pytest"))
    await settle(lambda: bool(first.told("tool_call")))
    await first.stop()
    codex.daemon.then["thread/items/list"] = meanwhile
    second = await codex.client()
    await settle(lambda: bool(second.endings()))
    (ended,) = second.told("tool_call")
    assert ended["status"] == "succeeded"
    assert len(second.endings()) == 1


# ------------------------------------------------------- what the service makes of it


async def test_a_thread_is_codexs_before_it_has_been_reached(codex: CodexMachine) -> None:
    """Or the mirror would read its rollout and tell the conversation a second time."""
    first = await codex.at_work()
    await first.stop()
    second = codex.next_client()
    await second.load()
    assert second.service.knows(THREAD)
    assert not await second.service._restart_safe(), "it has a turn there"
    assert await second.service.start("/bin/codex")
    assert second.service.knows(THREAD) and second.service.has_loaded(THREAD)


async def test_the_index_deletes_nothing_that_is_still_asked_for(codex: CodexMachine) -> None:
    """Codex takes a thread out of its lists before it says that it is archived."""
    first = await codex.at_work()
    await first.stop()
    await codex.thread.is_archived()
    archived = codex.daemon.errors["thread/resume"]
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    assert second.runner.behind
    codex.daemon.errors["thread/resume"] = archived
    await settle(lambda: len(second.endings()) == 1)


async def test_the_index_ends_no_turn_before_the_thread_is_joined(codex: CodexMachine) -> None:
    """The end is told below what was said before it."""
    first = await codex.at_work()
    await first.stop()
    await codex.thread.says("text-1", "All of them pass.")
    await codex.thread.ends()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    await asyncio.sleep(3 * session_module.IDLE_SETTLE_DELAY)
    assert second.endings() == []
    del codex.daemon.errors["thread/resume"]
    await second.caught_up()
    told = second.told("assistant_text", *TURN_KINDS)
    assert [each["kind"] for each in told] == ["assistant_text", "turn_completed"]


async def test_the_server_is_not_restarted_under_a_turn_it_was_left(codex: CodexMachine) -> None:
    """A new Codex on disk waits for the turn that nobody has come back to yet."""
    first = await codex.at_work()
    await first.stop()
    await codex.thread.ends()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    assert not await second.service._restart_safe()
    del codex.daemon.errors["thread/resume"]
    await second.caught_up()
    assert await second.service._restart_safe()


def listed(client: Client) -> dict[str, Any]:
    """The session as a hello lists it, but for how far its events have come."""
    shown = client.shown()
    return {name: shown[name] for name in shown if name not in {"updated_at", "last_seq"}}


async def test_a_thread_put_away_meanwhile_is_not_news(codex: CodexMachine) -> None:
    """Codex has it for whoever asks, and until this client has, its turn is under way."""
    first = await codex.in_a_terminal()
    before = listed(first)
    await first.stop()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.beside_a_terminal()
    await codex.thread.is_put_away()
    await asyncio.sleep(0.05)
    await second.service.refresh()
    assert listed(second) == before
    del codex.daemon.errors["thread/resume"]
    await second.caught_up()
    assert second.told("status", "meta", *TURN_KINDS) == []
