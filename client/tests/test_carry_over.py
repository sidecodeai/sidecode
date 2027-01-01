"""A client that is replaced in the middle of everything, and the next one that goes on (A86).

The CLI goes on in its terminal meanwhile. What one client knew of it, the next one knows, so the
apps see one turn, one card and one queue, whichever client is serving them.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from rc_client.channel import hook as question_hook
from rc_client.sessions import carried
from rc_client.sessions import mirror as mirror_module
from tests.limit_helpers import quick, write_record
from tests.restart_helpers import (
    TURN_KINDS,
    Machine,
    Run,
    Terminal,
    at_work,
    call,
    cards,
    delivered,
    endings,
    idle,
    result,
    send,
    taken,
    turn_over,
    until,
    words,
)


def shown(session: dict[str, Any]) -> dict[str, Any]:
    """What an app shows of a session, which a restart must not change."""
    names = ("state", "state_detail", "turn", "control", "queued", "title")
    return {name: session.get(name) for name in names}


async def test_a_turn_goes_on_over_a_restart(machine: Machine) -> None:
    terminal, first = await at_work(machine)
    before = first.sessions()["sess-1"]
    assert before["state"] == "running" and before["turn"] and before["control"] == "shared"
    await first.stop()

    second = await machine.client()
    assert shown(second.said["sess-1"]) == shown(before)
    entry = await second.attached()
    assert second.events(*TURN_KINDS, "meta", "user_message") == []
    assert all(each == second.said["sess-1"] for each in second.updates())

    # The command it was running ends, and then the turn: each is said once, as its own.
    terminal.write(result("toolu_1", "3 passed"), words("All green.", "a1"))
    await terminal.hook("Stop")
    await until(lambda: entry.session.state == "idle", "the end of the turn")
    [began], [ended] = first.events("tool_call"), second.events("tool_call")
    assert (began["status"], ended["status"]) == ("running", "succeeded")
    for same in ("block_id", "tool", "title", "input", "started_at"):
        assert ended[same] == began[same], same
    [completed] = second.events("turn_completed")
    assert completed["turn_id"] == before["turn"]["turn_id"]
    assert completed["stop_reason"] == "completed"
    assert first.events("turn_completed") == [] and second.events("turn_started") == []


# ------------------------------------------------------------------ the cards


async def asks_leave(terminal: Terminal, first: Run) -> str:
    """A permission prompt is up in the terminal and in the apps; its request id."""
    terminal.asks_leave("perm-1", "rm -rf build")
    await until(lambda: first.entry().session.state == "needs_approval", "the card")
    [(request_id, status)] = cards(first, "approval")
    assert status == "pending"
    return request_id


async def test_a_permission_prompt_is_answered_through_the_next_client(machine: Machine) -> None:
    terminal, first = await at_work(machine)
    request_id = await asks_leave(terminal, first)
    await first.stop()

    second = await machine.client()
    assert second.said["sess-1"]["state"] == "needs_approval"
    await second.attached()
    answer = {"session_id": "sess-1", "request_id": request_id, "option_id": "allow"}
    await second.hub.approve(answer)
    await until(lambda: terminal.verdicts, "the verdict")
    assert terminal.verdicts == [("perm-1", "allow")]
    assert cards(first, "approval") == [(request_id, "pending")]
    assert cards(second, "approval") == [(request_id, "resolved")], "one card, answered once"
    assert second.entry().session.state == "running"
    assert second.events(*TURN_KINDS) == []


async def test_an_answer_waits_for_the_bridge_to_dial_the_next_client(machine: Machine) -> None:
    """The app shows the card all the time, so it may be answered before the CLI can be reached."""
    terminal, first = await at_work(machine)
    request_id = await asks_leave(terminal, first)
    await first.stop()
    await terminal.hang_up()

    second = await machine.client()
    answer = {"session_id": "sess-1", "request_id": request_id, "option_id": "deny"}
    answering = asyncio.create_task(second.hub.approve(answer))
    await asyncio.sleep(0.05)
    assert not answering.done()
    terminal.dial()
    await asyncio.wait_for(answering, timeout=5)
    await until(lambda: terminal.verdicts, "the verdict")
    assert terminal.verdicts == [("perm-1", "deny")]


QUESTION = {
    "questions": [
        {
            "header": "Skew",
            "question": "How should the window treat skew?",
            "options": [{"label": "Clamp it"}, {"label": "Go monotonic"}],
            "multiSelect": False,
        }
    ]
}


async def test_a_question_is_answered_through_the_next_client(machine: Machine) -> None:
    """Its hook asks the next client the same, which finds the card up already."""
    terminal, first = await at_work(machine)
    hook = terminal.asks("AskUserQuestion", QUESTION)
    await until(lambda: first.entry().session.state == "needs_input", "the card")
    [(request_id, _)] = cards(first, "question")
    await first.stop()

    second = await machine.client()
    assert second.said["sess-1"]["state"] == "needs_input"
    [asked] = first.events("question")[0]["questions"]
    chosen = {asked["id"]: [asked["options"][1]["id"]]}
    await second.hub.answer({"session_id": "sess-1", "request_id": request_id, "answers": chosen})
    reply = await asyncio.wait_for(hook, timeout=5)
    assert reply is not None
    assert reply["answers"] == {"How should the window treat skew?": "Go monotonic"}
    assert cards(first, "question") == [(request_id, "pending")]
    assert cards(second, "question") == [(request_id, "resolved")]
    assert second.entry().session.state == "running"


async def test_an_answer_waits_for_the_hook_that_takes_it(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bridge has dialled, and the hook behind the question has still to."""
    terminal, first = await at_work(machine)
    hook = terminal.asks("AskUserQuestion", QUESTION)
    await until(lambda: first.entry().session.state == "needs_input", "the card")
    monkeypatch.setattr(question_hook, "REDIAL", 0.4)
    await first.stop()

    second = await machine.client()
    await second.attached()
    [card] = first.events("question")
    [asked] = card["questions"]
    answer = {"session_id": "sess-1", "request_id": card["request_id"]}
    chosen = {asked["id"]: [asked["options"][0]["id"]]}
    answering = asyncio.create_task(second.hub.answer(answer | {"answers": chosen}))
    await asyncio.sleep(0.05)
    assert not answering.done()
    await asyncio.wait_for(answering, timeout=5)
    reply = await asyncio.wait_for(hook, timeout=5)
    assert reply is not None
    assert reply["answers"] == {"How should the window treat skew?": "Clamp it"}


async def test_a_plan_is_approved_through_the_next_client(machine: Machine) -> None:
    terminal, first = await at_work(machine)
    hook = terminal.asks("ExitPlanMode", {"plan": "# Add retries\n\n- wrap the client\n"})
    await until(lambda: first.entry().session.state == "needs_approval", "the card")
    [(request_id, _)] = cards(first, "approval")
    await first.stop()

    second = await machine.client()
    option = first.events("approval")[0]["options"][0]["id"]
    await second.hub.approve(
        {"session_id": "sess-1", "request_id": request_id, "option_id": option}
    )
    reply = await asyncio.wait_for(hook, timeout=5)
    assert reply is not None and reply["answers"]["behavior"] == "allow"
    assert cards(second, "approval") == [(request_id, "resolved")]


async def test_a_question_answered_in_the_terminal_meanwhile_is_resolved_as_that(
    machine: Machine,
) -> None:
    """Claude Code ends the hook then, and the answer is in the transcript."""
    terminal, first = await at_work(machine)
    terminal.write(question_call("toolu_q"))
    hook = terminal.asks("AskUserQuestion", QUESTION)
    await until(lambda: first.entry().session.state == "needs_input", "the card")
    [(request_id, _)] = cards(first, "question")
    await first.stop()
    terminal.write(question_result("toolu_q", "Clamp it"))
    assert await hook is None

    second = await machine.client(dial_wait=0.5)
    await until(lambda: second.events("question"), "the card's end")
    [card] = second.events("question")
    assert (card["request_id"], card["status"], card["by"]) == (request_id, "resolved", "terminal")
    assert second.entry().session.state == "running"
    await asyncio.sleep(0.6)
    assert len(second.events("question")) == 1


async def test_a_question_whose_hook_is_gone_expires_when_it_should_have_come_back(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Esc in the terminal ends the hook as well, and leaves no row that names the question."""
    terminal, first = await at_work(machine)
    hook = terminal.asks("AskUserQuestion", QUESTION)
    await until(lambda: first.entry().session.state == "needs_input", "the card")
    [(request_id, _)] = cards(first, "question")
    monkeypatch.setattr(question_hook, "NEXT_DAEMON", 0.0)
    await first.stop()
    assert await hook is None

    second = await machine.client(dial_wait=0.2)
    await second.attached()
    assert second.entry().session.state == "needs_input"
    await until(lambda: second.events("question"), "the card's end")
    assert cards(second, "question") == [(request_id, "expired")]
    assert second.entry().session.state == "running"


def question_call(call_id: str) -> dict[str, Any]:
    row = call(call_id, "")
    row["message"]["content"][0] |= {"name": "AskUserQuestion", "input": QUESTION}
    return row


def question_result(call_id: str, chosen: str) -> dict[str, Any]:
    row = result(call_id, f"The person chose: {chosen}")
    return row | {"toolUseResult": {"answers": {QUESTION["questions"][0]["question"]: chosen}}}


# --------------------------------------------------------------- the messages


async def test_up_next_goes_on_one_message_at_each_turn_s_end(machine: Machine) -> None:
    terminal, first = await at_work(machine)
    for name in ("one", "two"):
        said = await send(first, f"m-{name}", name, mode="queue")
        assert said == {"accepted": "queued", "queued_id": f"m-{name}"}
    queue = first.events("queue")[-1]["pending"]
    await first.stop()

    second = await machine.client()
    assert second.said["sess-1"]["queued"] == 2
    entry = await second.attached()
    assert [(item["id"], item["text"], item["ts"]) for item in entry.queue] == [
        (item["id"], item["text"], item["ts"]) for item in queue
    ]
    assert taken(terminal) == [], "the turn is under way still"

    await turn_over(terminal, "a1")
    await until(lambda: taken(terminal) == ["one"], "the first message")
    message_id, _ = terminal.injected[0]
    await terminal.hook("UserPromptSubmit", prompt=channel_words(message_id, "one"))
    terminal.write(delivered(message_id, "one", "u2"))
    await turn_over(terminal, "a2")
    await until(lambda: taken(terminal) == ["one", "two"], "the second message")
    await until(lambda: second.events("user_message"), "the first message's bubble")
    assert [event["text"] for event in second.events("user_message")] == ["one"]
    assert second.events("queue")[-1]["pending"] == []


async def test_a_message_in_up_next_can_be_taken_back_from_the_next_client(
    machine: Machine,
) -> None:
    _, first = await at_work(machine)
    await send(first, "m-1", "never mind", mode="queue")
    await first.stop()

    second = await machine.client()
    await second.hub.queue_remove({"session_id": "sess-1", "queued_id": "m-1"})
    assert second.entry().queue == []
    assert second.events("queue")[-1]["pending"] == []


async def test_a_message_on_its_way_is_neither_lost_nor_sent_twice(machine: Machine) -> None:
    """The CLI has it, and its row comes with no client there to read it."""
    terminal, first = await idle(machine)
    assert await send(first, "m-1", "add a test") == {"accepted": "sent"}
    await until(lambda: terminal.injected, "the injection")
    [(message_id, _)] = terminal.injected
    [bubble] = first.events("user_message")
    await first.stop()
    terminal.write(delivered(message_id, "add a test", "u1"), call("toolu_1", "pytest -q"))

    second = await machine.client()
    assert second.said["sess-1"]["state"] == "running"
    entry = await second.attached()
    await until(lambda: second.events("tool_call"), "the rows")
    await asyncio.sleep(0.1)
    assert taken(terminal) == ["add a test"]
    assert all(event["block_id"] == bubble["block_id"] for event in second.events("user_message"))
    assert second.events(*TURN_KINDS) == []
    await turn_over(terminal, "a1")
    await until(lambda: entry.session.state == "idle", "the end of the turn")
    assert taken(terminal) == ["add a test"]


async def test_a_message_the_cli_let_go_of_meanwhile_goes_in_again(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude Code held it in a queue of its own, and cleared that with no client there to see."""
    quick(monkeypatch)
    terminal, first = await idle(machine)
    await send(first, "m-1", "add a test")
    await until(lambda: terminal.injected, "the injection")
    [(message_id, _)] = terminal.injected
    await first.stop()
    held = {"type": "queue-operation", "content": channel_words(message_id, "add a test")}
    terminal.write(
        held | {"operation": "enqueue"},
        held | {"operation": "remove", "reason": "cleared_on_cancel"},
    )

    second = await machine.client()
    await second.attached()
    await until(lambda: taken(terminal) == ["add a test", "add a test"], "the second try")
    assert second.events("error") == []


async def test_up_next_goes_out_as_soon_as_a_late_bridge_has_dialled(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The turn had ended meanwhile, and nothing else is going to happen in the session."""
    terminal, first = await at_work(machine, hooks=False)
    await send(first, "m-1", "then the docs", mode="queue")
    await first.stop()
    await terminal.hang_up()
    terminal.write(result("toolu_1", "3 passed"), words("All green.", "a1"))

    monkeypatch.setattr(mirror_module, "SCAN_INTERVAL", 60.0)
    second = await machine.client()
    await until(lambda: endings(second) == ["completed"], "the end of the turn")
    await asyncio.sleep(0.1)
    assert taken(terminal) == []
    terminal.dial()
    await until(lambda: taken(terminal) == ["then the docs"], "the message")


async def test_a_steered_message_is_handed_over_by_the_next_client(machine: Machine) -> None:
    terminal, first = await at_work(machine)
    assert await send(first, "m-1", "also the docs") == {"accepted": "steered"}
    await first.stop()

    second = await machine.client()
    await second.attached()
    reply = await terminal.hook("PostToolBatch")
    assert reply is not None and "also the docs" in str(reply["context"])
    assert second.events("error") == [] and taken(terminal) == []


async def test_a_message_sent_before_the_bridge_has_dialled_waits_for_it(
    machine: Machine,
) -> None:
    terminal, first = await idle(machine)
    await first.stop()
    await terminal.hang_up()

    second = await machine.client()
    sending = asyncio.create_task(send(second, "m-1", "go on"))
    await asyncio.sleep(0.05)
    assert not sending.done()
    terminal.dial()
    assert await sending == {"accepted": "sent"}
    await until(lambda: taken(terminal) == ["go on"], "the message")


def channel_words(message_id: str, text: str) -> str:
    return str(delivered(message_id, text, "")["message"]["content"])


# ------------------------------------------------- what became of the CLI


async def test_a_cli_that_finished_and_left_meanwhile_ends_its_turn_as_it_ended(
    machine: Machine,
) -> None:
    terminal, first = await at_work(machine)
    await first.stop()
    terminal.write(result("toolu_1", "3 passed"), words("All green.", "a1"))
    await terminal.ends()

    second = await machine.client()
    assert second.said["sess-1"]["state"] == "running", "nobody has looked yet"
    entry = second.entry()
    await until(lambda: entry.shared is None, "the session's release")
    assert endings(second) == ["completed"]
    assert [event["text"] for event in second.events("assistant_text")] == ["All green."]
    assert (entry.session.state, entry.session.control) == ("idle", "none")


async def test_a_cli_that_left_in_the_middle_of_its_turn_ends_it_as_stopped(
    machine: Machine,
) -> None:
    terminal, first = await at_work(machine)
    request_id = await asks_leave(terminal, first)
    await first.stop()
    await terminal.ends()

    second = await machine.client()
    await until(lambda: second.entry().shared is None, "the session's release")
    assert endings(second) == ["stopped"]
    assert cards(second, "approval") == [(request_id, "expired")]
    assert second.entry().session.control == "none"


async def test_a_bridge_that_never_dials_leaves_the_session_to_the_terminal(
    machine: Machine,
) -> None:
    """The CLI is there, and the device cannot reach it: as when its bridge goes with a client."""
    terminal, first = await at_work(machine)
    await send(first, "m-1", "later", mode="queue")
    await first.stop()
    await terminal.hang_up()

    second = await machine.client(dial_wait=0.1)
    await until(lambda: second.entry().shared is None, "the session's release")
    await until(lambda: second.entry().session.control == "terminal", "the terminal")
    assert [item["id"] for item in second.entry().queue] == ["m-1"], "the message is the person's"


async def test_a_later_process_with_the_same_pid_is_not_the_cli(machine: Machine) -> None:
    terminal, first = await at_work(machine)
    await first.stop()
    terminal.started = "Wed Nov 18 10:00:00 2026"
    await terminal.hang_up()

    second = await machine.client(dial_wait=30.0)
    await until(lambda: second.entry().shared is None, "the session's release")
    assert endings(second) == ["stopped"]


async def test_a_new_cli_in_the_terminal_s_place_begins_afresh(machine: Machine) -> None:
    """The person quit and resumed the session while no client ran, and got the same pid."""
    terminal, first = await at_work(machine)
    request_id = await asks_leave(terminal, first)
    await first.stop()
    terminal.started = "Wed Nov 18 10:00:00 2026"

    second = await machine.client(dial_wait=30.0)
    entry = await second.attached()
    await until(lambda: cards(second, "approval"), "the card's end")
    assert cards(second, "approval") == [(request_id, "expired")]
    assert entry.shared is not None and entry.shared.approvals == {}


async def test_a_cli_that_moved_to_another_session_meanwhile_is_attached_there(
    machine: Machine,
) -> None:
    """`/clear` with no client to hear the hook: Claude Code's own record says where the CLI is."""
    terminal, first = await at_work(machine)
    await first.stop()
    write_record(terminal.pid, "sess-2", updatedAt=int(time.time() * 1000) + 1000)

    second = await machine.client(dial_wait=30.0)
    await second.attached("sess-2")
    await until(lambda: second.entry().shared is None, "the session it left")
    assert endings(second) == ["stopped"]
    assert second.entry("sess-2").session.control == "shared"


async def test_a_subagent_that_ended_meanwhile_is_not_waited_for(machine: Machine) -> None:
    terminal, first = await at_work(machine)
    for name in ("one", "two"):
        await terminal.hook("SubagentStart", agent_id=name)
        terminal.subagent_writes(name, words("Looking.", name, ends=False))
    terminal.write(result("toolu_1", "started"), words("Both are at it.", "a1"))
    await terminal.hook("Stop")
    await asyncio.sleep(0.1)
    assert first.entry().session.state == "running", "its subagents are at work"
    await first.stop()
    terminal.subagent_writes("one", words("Found it.", "one-2"))

    second = await machine.client()
    entry = await second.attached()
    assert entry.shared is not None
    agents = entry.shared.agents
    await until(lambda: set(agents.seen) == {"two"}, "the one that ended")
    await asyncio.sleep(0.1)
    assert entry.session.state == "running" and endings(second) == []
    terminal.subagent_writes("two", words("So did I.", "two-2"))
    await terminal.hook("SubagentStop", agent_id="two")
    await until(lambda: entry.session.state == "idle", "the end of the turn")
    assert endings(second) == ["completed"]


# ------------------------------------------------------------- the record


async def test_a_turn_goes_on_although_no_reader_was_left(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last pass over the transcripts took too long for the stop to wait for its end."""
    terminal, first = await at_work(machine, hooks=False)
    monkeypatch.setattr(first.mirror, "_leave_readers", lambda: None)
    await first.stop()

    second = await machine.client()
    entry = await second.attached()
    await asyncio.sleep(0.1)
    assert entry.session.state == "running" and second.events(*TURN_KINDS) == []
    terminal.write(result("toolu_1", "3 passed"), words("All green.", "a1"))
    await until(lambda: entry.session.state == "idle", "the end of the turn")
    assert endings(second) == ["completed"] and second.events("turn_started") == []


async def test_what_one_client_had_no_time_to_take_up_the_next_one_gets(
    machine: Machine,
) -> None:
    """Two updates in a row: the second client stops before the CLI has dialled it."""
    terminal, first = await at_work(machine)
    request_id = await asks_leave(terminal, first)
    await send(first, "m-1", "later", mode="queue")
    before = first.sessions()["sess-1"]
    await first.stop()
    await terminal.hang_up()
    second = await machine.client()
    await second.stop()
    terminal.dial()

    third = await machine.client()
    assert shown(third.said["sess-1"]) == shown(before)
    assert second.events(*TURN_KINDS, "approval", "queue") == []
    await third.attached()
    answer = {"session_id": "sess-1", "request_id": request_id, "option_id": "allow"}
    await third.hub.approve(answer)
    await until(lambda: terminal.verdicts == [("perm-1", "allow")], "the verdict")
    await turn_over(terminal, "a1")
    await until(lambda: taken(terminal) == ["later"], "the message")


async def test_a_record_from_long_ago_says_nothing_of_the_work_and_keeps_the_messages(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The computer slept, or the client stayed off: the turn of then is nobody's now."""
    terminal, first = await at_work(machine)
    request_id = await asks_leave(terminal, first)
    await send(first, "m-1", "later", mode="queue")
    await first.stop()
    await terminal.ends()
    monkeypatch.setattr(carried, "FRESH_FOR", -1.0)

    second = await machine.client()
    said = second.said["sess-1"]
    assert (said["state"], said["turn"], said["control"]) == ("idle", None, "none")
    assert said["queued"] == 1
    assert endings(second) == ["stopped"]
    assert cards(second, "approval") == [(request_id, "expired")]


async def test_the_record_is_good_for_one_start(machine: Machine) -> None:
    """A client that is killed leaves none, and the one before it is not believed again."""
    terminal, first = await at_work(machine)
    await first.stop()
    second = await machine.client()
    assert second.said["sess-1"]["state"] == "running"
    await second.attached()
    await second.die()
    await terminal.ends()

    third = await machine.client()
    assert third.said["sess-1"]["state"] == "idle"
    assert third.said["sess-1"]["turn"] is None
