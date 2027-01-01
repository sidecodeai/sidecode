"""A client that is replaced while Codex works goes on with it as if nothing had happened (A86).

The first client is stopped in order in the middle of a turn, and a second one starts over the same
registry. What the gateway gets from the two together is what one client would have sent.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from rc_client.agents.codex.daemon import missed
from rc_client.agents.codex.daemon import session as session_module
from rc_client.agents.codex.errors import METHOD_NOT_FOUND
from rc_client.agents.codex.translate import CodexTranslator
from rc_client.errors import RcError
from rc_client.ids import block_uuid
from rc_client.models import now_ms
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
from tests.helpers import drained
from tests.test_codex_daemon_sessions import CHILD, THREAD, child_row, settle

# What an app shows of a session in its list.
SHOWN = ("state", "state_detail", "turn", "control", "queued", "subagents")


def prompts(codex: CodexMachine) -> list[str]:
    """The prompts that began a turn."""
    return [each["input"][0]["text"] for each in codex.daemon.sent("turn/start")]


async def test_the_next_client_goes_on_with_all_of_it(codex: CodexMachine) -> None:
    """A turn with a command under way, an open card, a steered message and two that wait."""
    thread = codex.thread
    first = await codex.at_work()
    await thread.starts(command("call-1", "pytest"))
    await thread.prints("call-1", "12 passed\n")
    await thread.starts(command("call-2", "git commit"))
    await thread.asks(7, *leave_to_run("call-2", "git commit"))
    asked = await first.card()
    assert await first.send("m-2", "and the docs") == {"accepted": "steered"}
    for request_id, text in (("m-3", "then tag it"), ("m-4", "then push")):
        assert (await first.send(request_id, text, mode="queue"))["accepted"] == "queued"
    before = first.shown()
    await first.stop()
    assert first.endings() == []

    await thread.prints("call-1", "1 failed\n")
    await thread.finishes("call-1", status="failed", exitCode=1)

    second = await codex.client()
    await second.caught_up()
    for same in SHOWN:
        assert second.said[same] == before[same] == second.shown()[same], same
    assert second.told("status", "approval", "user_message", *TURN_KINDS) == []
    (ended,) = second.told("tool_call")
    assert (ended["block_id"], ended["status"]) == (block_uuid("call-1"), "failed")
    assert ended["output"] == "12 passed\n1 failed\n"

    await second.allow(asked)
    assert (await thread.hears())["result"] == {"decision": "accept"}
    await settle(lambda: bool(second.told("approval")))
    (decided,) = second.told("approval")
    assert (decided["block_id"], decided["status"]) == (asked["block_id"], "resolved")
    await thread.finishes("call-2", status="completed", exitCode=0)
    await thread.reads("and the docs")
    await thread.says("text-1", "Both are done.")
    await settle(lambda: bool(second.told("assistant_text")))
    assert [each["block_id"] for each in second.told("user_message")] == [block_uuid("m-2")]
    assert second.endings() == []

    await thread.ends()
    await settle(lambda: len(thread.turns) == 2)
    assert second.endings() == [(before["turn"]["turn_id"], "completed")]
    await settle(lambda: second.shown()["state"] == "running")
    await drained(second.hub.entry(THREAD))
    assert prompts(codex) == ["mend the tests", "then tag it"]
    assert [item["text"] for item in second.hub.entry(THREAD).queue] == ["then push"]


# ------------------------------------------------------------------- the items


async def test_words_written_meanwhile_are_told_once(codex: CodexMachine) -> None:
    thread = codex.thread
    first = await codex.at_work()
    await thread.starts(message("text-1"))
    await thread.writes("text-1", "One. ")
    await settle(lambda: first.words() == "One. ")
    await first.stop()

    await thread.writes("text-1", "Two. ")
    second = await codex.client()
    await second.caught_up()
    await thread.writes("text-1", "Three.")
    await settle(lambda: second.words() == "Two. Three.")
    await thread.finishes("text-1")
    await settle(lambda: second.told("assistant_text")[-1]["done"])
    assert second.told("assistant_text")[-1]["text"] == "One. Two. Three."


async def test_a_listing_that_is_late_costs_none_of_the_words(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing says again what was said meanwhile, so it is worth another question."""
    monkeypatch.setattr(missed, "ANSWER_TIMEOUT", 0.1)
    monkeypatch.setattr(missed, "ASK_AGAIN", (0.1, 0.1))
    thread, listing = codex.thread, "thread/items/list"
    first = await codex.at_work()
    await thread.starts(message("text-1"))
    await thread.writes("text-1", "I look ")
    await settle(lambda: first.words() == "I look ")
    await first.stop()

    await thread.writes("text-1", "at them.")
    await thread.finishes("text-1")
    await thread.says("text-2", "It is done.")
    await thread.ends()
    asked = len(codex.daemon.sent(listing))
    codex.daemon.silent.add(listing)
    second = await codex.client()
    await settle(lambda: len(codex.daemon.sent(listing)) > asked)
    codex.daemon.silent.discard(listing)
    await second.caught_up()
    whole = [each["text"] for each in second.told("assistant_text") if each["done"]]
    assert whole == ["I look at them.", "It is done."]
    assert [reason for _, reason in second.endings()] == ["completed"]


async def test_what_a_command_printed_meanwhile_is_added_to_the_rest(codex: CodexMachine) -> None:
    thread = codex.thread
    first = await codex.at_work()
    await thread.starts(command("call-1", "pytest"))
    await thread.prints("call-1", "12 passed\n")
    await settle(lambda: bool(first.told("tool_call")))
    await first.stop()

    await thread.prints("call-1", "1 failed\n")
    second = await codex.client()
    await settle(lambda: bool(second.told("tool_call")))
    (running,) = second.told("tool_call")
    assert (running["status"], running["output"]) == ("running", "12 passed\n1 failed\n")
    assert running["title"] == "pytest"


async def test_what_began_meanwhile_goes_on_from_what_it_has_come_to(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The apps have nothing of it, and Codex gives all of it as it says that it began."""
    monkeypatch.setattr(session_module, "OUTPUT_THROTTLE", 0.0)
    thread = codex.thread
    first = await codex.at_work()
    await first.stop()

    await thread.starts(message("text-1"))
    await thread.writes("text-1", "One. ")
    await thread.starts(command("call-1", "pytest"))
    await thread.prints("call-1", "12 passed\n")
    second = await codex.client()
    await second.caught_up()
    await thread.writes("text-1", "Two.")
    await thread.prints("call-1", "1 failed\n")
    await settle(lambda: second.words() == "One. Two.")
    await settle(lambda: len(second.told("tool_call")) == 2)
    printed = [each["output"] for each in second.told("tool_call")]
    assert printed == ["12 passed\n", "12 passed\n1 failed\n"]


async def test_an_older_codex_tells_the_rest_with_the_end(codex: CodexMachine) -> None:
    """It says nothing again of what is under way, and has no words of it in its listing."""
    thread = codex.thread
    thread.tells_again = False
    first = await codex.at_work()
    await thread.starts(message("text-1"))
    await thread.writes("text-1", "One. ")
    await first.stop()

    await thread.writes("text-1", "Two.")
    second = await codex.client()
    await second.caught_up()
    assert second.told("assistant_text") == []
    await thread.finishes("text-1")
    await settle(lambda: bool(second.told("assistant_text")))
    assert [each["text"] for each in second.told("assistant_text")] == ["One. Two."]


async def test_what_began_and_ended_meanwhile_is_told_in_its_order(codex: CodexMachine) -> None:
    thread = codex.thread
    first = await codex.at_work()
    await thread.says("text-1", "I look at the tests.")
    await settle(lambda: bool(first.told("assistant_text")))
    await first.stop()

    began = now_ms() - 400
    await thread.starts(command("call-1", "pytest"), at=began)
    await thread.finishes("call-1", status="completed", exitCode=0)
    await thread.says("text-2", "They pass.")
    second = await codex.client()
    await second.caught_up()
    told = second.told("assistant_text", "tool_call")
    assert [each["block_id"] for each in told] == [block_uuid("call-1"), block_uuid("text-2")]
    assert told[0]["started_at"] == began and told[0]["duration_ms"] >= 400


async def test_a_command_ends_after_its_turn_and_after_its_client(codex: CodexMachine) -> None:
    """Codex leaves a command running in the background, which ends in a later turn."""
    thread = codex.thread
    first = await codex.at_work()
    await thread.starts(command("call-1", "npm run dev"))
    await thread.ends()
    await settle(lambda: len(first.endings()) == 1)
    await first.send("m-2", "now the docs")
    await thread.reads("now the docs")
    await settle(lambda: first.shown()["state"] == "running")
    await first.stop()

    await thread.finishes("call-1", status="completed", exitCode=0, aggregatedOutput="bye")
    second = await codex.client()
    await second.caught_up()
    (ended,) = second.told("tool_call")
    assert (ended["block_id"], ended["output"]) == (block_uuid("call-1"), "bye")
    assert second.told("user_message", *TURN_KINDS) == []


# ------------------------------------------------------------------- the turns


@pytest.mark.parametrize(
    ("status", "reason", "stop_reason"),
    [
        ("completed", None, "completed"),
        ("interrupted", None, "interrupted"),
        ("failed", "stream disconnected", "error"),
    ],
)
async def test_a_turn_that_ended_meanwhile_ends_as_it_did(
    codex: CodexMachine, status: str, reason: str | None, stop_reason: str
) -> None:
    thread = codex.thread
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await first.send("m-2", "then the docs", mode="queue")
    await first.stop()

    await thread.says("text-1", "That is all.")
    await thread.ends(status, reason)
    second = await codex.client()
    assert second.said["turn"] == turn
    await second.caught_up()
    assert second.endings()[0] == (turn["turn_id"], stop_reason)
    assert [each["message"] for each in second.told("error")] == ([reason] if reason else [])
    kinds = [each["kind"] for each in second.told("assistant_text", *TURN_KINDS)]
    assert kinds[:2] == ["assistant_text", "turn_completed"]

    await settle(lambda: prompts(codex) == ["mend the tests", "then the docs"])
    await drained(second.hub.entry(THREAD))
    assert len(second.endings()) == 1


async def test_it_ends_where_codex_cannot_say_how(codex: CodexMachine) -> None:
    """A version that lists no turns tells by the thread's status that it is over."""
    codex.daemon.errors["thread/turns/list"] = "unknown method"
    codex.daemon.error_codes["thread/turns/list"] = METHOD_NOT_FOUND
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await first.stop()

    await codex.thread.says("text-1", "That is all.")
    second = await codex.client()
    await second.caught_up()
    assert second.told(*TURN_KINDS) == []
    await second.stop()

    await codex.thread.ends()
    third = await codex.client()
    await third.caught_up()
    assert third.endings() == [(turn["turn_id"], "completed")]
    assert third.told("assistant_text") == []


async def test_a_turn_begun_meanwhile_is_one_of_its_own(codex: CodexMachine) -> None:
    thread = codex.thread
    first = await codex.at_work()
    turn = first.shown()["turn"]
    assert first.shown()["control"] == "remote"
    await first.stop()

    await thread.ends()
    await thread.begins("turn-2")
    await thread.reads("and the docs", client_id="tui-1")
    await thread.says("text-2", "I look at them.")
    second = codex.next_client()
    await second.reach()
    await second.caught_up()
    assert second.endings() == [(turn["turn_id"], "completed")]
    (begun,) = second.told("turn_started")
    assert begun["trigger"] == "terminal"
    (asked,) = second.told("user_message")
    assert (asked["text"], asked["source"]) == ("and the docs", "terminal")
    shown = second.shown()
    assert (shown["state"], shown["turn"]["turn_id"]) == ("running", begun["turn_id"])
    assert shown["control"] == "shared", "there is a terminal in it now"

    await thread.ends()
    await settle(lambda: len(second.endings()) == 2)
    assert second.endings()[1] == (begun["turn_id"], "completed")


async def test_what_was_set_in_a_terminal_meanwhile_is_told(codex: CodexMachine) -> None:
    first = await codex.at_work()
    await first.stop()
    codex.thread.settings["model"] = "gpt-5.4-mini"
    second = await codex.client()
    await second.caught_up()
    assert [each["model"] for each in second.told("meta")] == ["gpt-5.4-mini"]


async def test_an_item_that_cannot_be_read_costs_itself_alone(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def item(self: CodexTranslator, raw: dict[str, Any], *rest: Any) -> list[Any]:
        if raw["id"] == "text-1":
            raise TypeError("what is this?")
        return translated(self, raw, *rest)

    first = await codex.at_work()
    await first.stop()
    await codex.thread.says("text-1", "One.")
    await codex.thread.says("text-2", "Two.")
    await codex.thread.ends()
    translated = CodexTranslator.item
    monkeypatch.setattr(CodexTranslator, "item", item)
    second = await codex.client()
    await second.caught_up()
    assert [each["text"] for each in second.told("assistant_text")] == ["Two."]
    assert len(second.endings()) == 1


async def test_a_turn_from_a_terminal_goes_on_as_one(codex: CodexMachine) -> None:
    first = await codex.in_a_terminal()
    before = first.shown()
    assert (before["state"], before["control"]) == ("running", "shared")
    await first.stop()

    second = await codex.beside_a_terminal()
    await second.caught_up()
    assert {name: second.said[name] for name in SHOWN} == {name: before[name] for name in SHOWN}
    assert second.told("status", "meta", "user_message", *TURN_KINDS) == []
    await codex.thread.ends()
    await settle(lambda: len(second.endings()) == 1)
    assert second.shown()["control"] == "shared"


async def test_a_turn_whose_id_nobody_had_heard_can_be_stopped(codex: CodexMachine) -> None:
    """A thread that was met in the middle of a turn has one without Codex's own id for it."""
    thread = codex.thread
    await thread.begins("turn-1")
    first = await codex.client()
    await settle(lambda: first.shown()["state"] == "running")
    turn = first.shown()["turn"]
    await first.stop()

    second = await codex.client()
    await second.caught_up()
    assert second.told(*TURN_KINDS) == []
    await second.hub.stop({"session_id": THREAD})
    assert codex.daemon.sent("turn/interrupt") == [{"threadId": THREAD, "turnId": "turn-1"}]
    await settle(lambda: second.endings() == [(turn["turn_id"], "interrupted")])


# --------------------------------------------------------------- the subagents


async def with_a_subagent(codex: CodexMachine) -> Client:
    """A turn that has started a subagent."""
    first = await codex.at_work()
    codex.thread.others[CHILD] = child_row()
    await codex.daemon.notify("thread/started", {"thread": child_row()})
    await settle(lambda: (first.shown()["subagents"] or {}).get("working") == 1)
    return first


async def held_open(codex: CodexMachine) -> Client:
    """A turn that is over but for the subagent it started."""
    first = await with_a_subagent(codex)
    await codex.thread.ends()
    await settle(lambda: first.runner._held is not None)
    return first


async def test_a_turn_held_open_by_a_subagent_waits_for_it(codex: CodexMachine) -> None:
    first = await held_open(codex)
    before = first.shown()
    await first.stop()

    second = await codex.client()
    await second.caught_up()
    assert {name: second.shown()[name] for name in SHOWN} == {name: before[name] for name in SHOWN}
    assert second.told(*TURN_KINDS) == []
    idle = {"threadId": CHILD, "status": {"type": "idle"}}
    await codex.daemon.notify("thread/status/changed", idle)
    await settle(lambda: second.endings() == [(before["turn"]["turn_id"], "completed")])
    assert (second.shown()["subagents"] or {}).get("working") == 0


async def test_it_ends_when_the_subagent_ended_meanwhile(codex: CodexMachine) -> None:
    first = await held_open(codex)
    turn = first.shown()["turn"]
    await first.stop()

    codex.thread.others[CHILD] = child_row(status={"type": "notLoaded"})
    second = await codex.client()
    await second.caught_up()
    assert second.endings() == [(turn["turn_id"], "completed")]


async def test_the_time_without_a_client_is_no_silence_of_a_subagent(codex: CodexMachine) -> None:
    """The thread does its own part of the turn meanwhile, and only the subagent is left at work."""
    first = await with_a_subagent(codex)
    turn = first.shown()["turn"]
    await first.stop()
    await codex.thread.ends()
    second = await codex.client()
    await second.caught_up()
    await asyncio.sleep(0.05)
    assert second.endings() == []
    assert second.shown()["turn"] == turn


async def test_a_subagent_codex_says_nothing_of_is_still_at_work(codex: CodexMachine) -> None:
    first = await held_open(codex)
    await first.stop()
    codex.daemon.errors["thread/read"] = "unknown method"
    codex.daemon.error_codes["thread/read"] = METHOD_NOT_FOUND
    second = codex.next_client()
    await second.reach()
    await second.caught_up()
    await asyncio.sleep(0.05)
    assert second.endings() == []
    idle = {"threadId": CHILD, "status": {"type": "idle"}}
    await codex.daemon.notify("thread/status/changed", idle)
    await settle(lambda: [status for _, status in second.endings()] == ["completed"])


async def test_a_subagent_is_known_before_the_index_has_been_read(codex: CodexMachine) -> None:
    first = await held_open(codex)
    turn = first.shown()["turn"]
    await first.stop()
    second = codex.next_client()
    await second.reach()
    await second.caught_up()
    idle = {"threadId": CHILD, "status": {"type": "idle"}}
    await codex.daemon.notify("thread/status/changed", idle)
    await settle(lambda: second.endings() == [(turn["turn_id"], "completed")])


async def test_a_subagent_ends_no_turn_before_the_thread_is_joined(codex: CodexMachine) -> None:
    """The thread may have been told of its end, and have gone on with that."""
    first = await held_open(codex)
    turn = first.shown()["turn"]
    second = await not_let_in_yet(codex, first)
    codex.thread.others[CHILD] = child_row(status={"type": "idle"})
    idle = {"threadId": CHILD, "status": {"type": "idle"}}
    await codex.daemon.notify("thread/status/changed", idle)
    await asyncio.sleep(0.05)
    assert second.endings() == []
    let_in(codex)
    await second.caught_up()
    assert second.endings() == [(turn["turn_id"], "completed")]


# --------------------------------------------- what an app asks before the join


async def not_let_in_yet(codex: CodexMachine, first: Client) -> Client:
    """The next client, which Codex does not let into the thread for now."""
    await first.stop()
    codex.daemon.errors["thread/resume"] = CLOSING
    second = await codex.client()
    assert second.runner.behind
    return second


def let_in(codex: CodexMachine) -> None:
    del codex.daemon.errors["thread/resume"]


async def test_stop_does_not_wait_for_the_thread(codex: CodexMachine) -> None:
    first = await codex.at_work()
    turn = first.shown()["turn"]
    second = await not_let_in_yet(codex, first)
    params: dict[str, Any] = {"session_id": THREAD}
    stopping = second.hub.stop(params)
    codex.daemon.then["turn/interrupt"] = lambda: _now(lambda: let_in(codex))
    await stopping
    assert codex.daemon.sent("turn/interrupt") == [{"threadId": THREAD, "turnId": "turn-1"}]
    await second.caught_up()
    assert second.endings() == [(turn["turn_id"], "interrupted")]


async def _now(act: Any) -> None:
    act()


async def test_stop_waits_to_hear_which_turn_it_is(codex: CodexMachine) -> None:
    """Only the thread can tell the id of a turn that the last client met under way."""
    await codex.thread.begins("turn-1")
    first = await codex.client()
    await settle(lambda: first.shown()["state"] == "running")
    turn = first.shown()["turn"]
    second = await not_let_in_yet(codex, first)
    stopping = asyncio.create_task(second.hub.stop({"session_id": THREAD}))
    await asyncio.sleep(0.05)
    assert not stopping.done()
    let_in(codex)
    await stopping
    assert codex.daemon.sent("turn/interrupt") == [{"threadId": THREAD, "turnId": "turn-1"}]
    await settle(lambda: second.endings() == [(turn["turn_id"], "interrupted")])


async def test_stop_says_when_it_has_waited_in_vain(
    codex: CodexMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Codex was told nothing, so the apps are not shown that the turn is being stopped."""
    monkeypatch.setattr(session_module, "CLOSE_DRAIN_TIMEOUT", 0.05)
    await codex.thread.begins("turn-1")
    first = await codex.client()
    await settle(lambda: first.shown()["state"] == "running")
    second = await not_let_in_yet(codex, first)
    with pytest.raises(RcError) as refused:
        await second.hub.stop({"session_id": THREAD})
    assert refused.value.code == "timeout"
    assert second.told("status") == []
    let_in(codex)
    await second.caught_up()
    await codex.thread.ends()
    await settle(lambda: [reason for _, reason in second.endings()] == ["completed"])


async def test_a_message_joins_the_turn_before_the_client_does(codex: CodexMachine) -> None:
    second = await not_let_in_yet(codex, await codex.at_work())
    assert await second.send("m-2", "and the docs") == {"accepted": "steered"}
    await codex.thread.reads("and the docs")
    let_in(codex)
    await second.caught_up()
    assert [each["block_id"] for each in second.told("user_message")] == [block_uuid("m-2")]
    assert prompts(codex) == ["mend the tests"]


async def test_a_message_waits_where_the_turn_had_ended_meanwhile(codex: CodexMachine) -> None:
    """Nobody knows yet that it has, and a second turn beside one under way would be worse."""
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await first.stop()
    await codex.thread.ends()
    second = await not_let_in_yet(codex, first)
    assert (await second.send("m-2", "and the docs"))["accepted"] == "queued"
    assert prompts(codex) == ["mend the tests"]
    let_in(codex)
    await settle(lambda: prompts(codex) == ["mend the tests", "and the docs"])
    await settle(lambda: second.shown()["state"] == "running")
    assert second.endings() == [(turn["turn_id"], "completed")]
    await drained(second.hub.entry(THREAD))
    assert len(second.told("user_message")) == 1
