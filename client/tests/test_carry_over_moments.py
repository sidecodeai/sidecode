"""What the stop of one client or the start of the next comes upon (A86).

Each of these is an instant that hardly anybody meets, and that somebody will, on computers whose
client is replaced while they work: a request that is waiting for its turn, a resume that is being
sent, a command the CLI is still at.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from rc_client import tailing
from rc_client.channel import hook as question_hook
from rc_client.errors import STOPPING, RcError
from rc_client.models import AgentInfo, Command
from rc_client.sessions import carry_over, shared
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions.resume import RESUME_PROMPT, ResumeScheduler
from tests.limit_helpers import Clock, write_record
from tests.restart_helpers import (
    Machine,
    Run,
    at_work,
    call,
    cards,
    endings,
    idle,
    prompt,
    result,
    send,
    taken,
    until,
    words,
)


@pytest.mark.parametrize("what", ["a message", "a command"])
async def test_what_gets_its_turn_after_the_record_is_refused(machine: Machine, what: str) -> None:
    """The next client knows nothing of it, so nobody may be told that it went through."""
    terminal, first = await idle(machine)
    hub, entry = first.hub, first.entry()

    async def listed(entry: Any) -> list[Command]:
        return [Command("compact", "Free up context")]

    hub._agents = lambda: [AgentInfo("claude", True, capabilities=["commands", "steer"])]
    hub.agents_commands = listed  # type: ignore[method-assign]
    asked = {"session_id": "sess-1", "id": "m-1"}
    await entry.lock.acquire()  # something is being typed into the terminal
    if what == "a message":
        serving = asyncio.create_task(hub.send(asked | {"text": "add a test"}))
    else:
        serving = asyncio.create_task(hub.command(asked | {"name": "compact"}))
    await asyncio.sleep(0.05)
    assert not serving.done()
    hub.begin_close()
    hub.write_down()
    entry.lock.release()
    with pytest.raises(RcError, match=STOPPING) as refusal:
        await serving
    assert refusal.value.code == "agent_unavailable"
    assert entry.queue == [] and taken(terminal) == []


async def test_a_cli_that_cannot_be_looked_at_is_let_go_of_once_it_has_ended(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    terminal, first = await at_work(machine)
    await first.stop()
    await terminal.ends()

    async def look(pid: int) -> str | None:
        raise BlockingIOError(35, "Resource temporarily unavailable")

    monkeypatch.setattr(machine, "started", look)
    second = await machine.client(dial_wait=0.3)
    await until(lambda: second.entry().shared is None, "the release")
    assert second.entry().session.state == "idle"


def asking(words: str) -> dict[str, Any]:
    options = [{"label": label, "description": ""} for label in ("Yes", "No")]
    asked = {"question": words, "header": "Choice", "multiSelect": False, "options": options}
    return {"questions": [asked]}


def asked_row(call_id: str, words: str) -> dict[str, Any]:
    row = call(call_id, "")
    row["message"]["content"][0] |= {"name": "AskUserQuestion", "input": asking(words)}
    return row


def answered_row(call_id: str, words: str) -> dict[str, Any]:
    return result(call_id, "answered") | {"toolUseResult": {"answers": {words: "Yes"}}}


async def test_the_answer_to_the_question_before_leaves_this_one_open(machine: Machine) -> None:
    """The next client may hear of a new question before it has read how the last one went."""
    terminal, client = await at_work(machine)
    terminal.write(asked_row("toolu_a", "Delete the old table?"))
    hook = terminal.asks("AskUserQuestion", asking("Run the tests first?"))
    await until(lambda: client.entry().session.state == "needs_input", "the card")
    terminal.write(answered_row("toolu_a", "Delete the old table?"))
    await asyncio.sleep(0.3)
    assert client.entry().session.state == "needs_input" and not hook.done()

    terminal.write(asked_row("toolu_b", "Run the tests first?"))
    terminal.write(answered_row("toolu_b", "Run the tests first?"))
    assert (await hook or {})["answers"] is None, "the terminal has answered"
    assert [status for _, status in cards(client, "question")][-1] == "resolved"


@pytest.mark.parametrize("named", [True, False], ids=["hooks of today", "older hooks"])
async def test_a_question_behind_the_one_left_open_has_a_card_of_its_own(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, named: bool
) -> None:
    """The first was answered in the terminal, and the next client has still to read so."""
    terminal, first = await at_work(machine)
    hook = terminal.asks("AskUserQuestion", asking("Delete the old table?"), named=named)
    await until(lambda: cards(first, "question"), "the first card")
    await first.stop()
    monkeypatch.setattr(question_hook, "NEXT_DAEMON", 0.0)
    assert await hook is None, "Claude Code has ended it"
    monkeypatch.setattr(question_hook, "NEXT_DAEMON", 5.0)

    second = await machine.client()
    hook = terminal.asks("AskUserQuestion", asking("Run the tests first?"), named=named)
    await until(lambda: len(cards(second, "question")) == 2, "the second card")
    [(before, expired), (now, pending)] = cards(second, "question")
    assert (before, expired) == (cards(first, "question")[0][0], "expired")
    assert pending == "pending" and now != before
    [asked] = second.events("question")[-1]["questions"]
    assert asked["prompt"] == "Run the tests first?"
    await second.attached()
    chosen = {asked["id"]: [asked["options"][0]["id"]]}
    await second.hub.answer({"session_id": "sess-1", "request_id": now, "answers": chosen})
    assert (await hook or {})["answers"] == {"Run the tests first?": "Yes"}


def typed_row(command: str) -> dict[str, Any]:
    told = f"<command-name>/{command}</command-name>\n<command-args></command-args>"
    return {"type": "user", "uuid": "c1", "message": {"role": "user", "content": told}}


async def test_the_next_client_waits_for_a_command_the_last_one_typed(machine: Machine) -> None:
    """`/compact` takes minutes: nothing goes in meanwhile, and its row is not drawn again."""
    terminal, first = await idle(machine)

    async def drawn() -> None:
        pass

    await first.hub.shared.expect_echo(first.entry(), ["/compact"], drawn).show()
    await send(first, "m-1", "then the tests", mode="queue")
    await first.stop()

    second = await machine.client()
    await second.attached()
    await asyncio.sleep(0.3)
    assert taken(terminal) == [], "Claude Code is at the command still"
    terminal.write(typed_row("compact"))
    await until(lambda: taken(terminal) == ["then the tests"], "the message")
    assert [event["text"] for event in second.events("user_message")] == ["then the tests"]


async def test_what_an_older_client_went_on_with_does_not_come_back(machine: Machine) -> None:
    """It neither reads the record nor deletes it, and told the apps that Up next is empty."""
    _, first = await at_work(machine)
    await send(first, "m-1", "deploy it", mode="queue")
    await first.stop()

    async def nothing() -> None:
        pass

    older = Run(machine)
    older.hub.take_up = nothing  # type: ignore[method-assign]
    older.hub.write_down = lambda: None  # type: ignore[method-assign]
    machine.runs.append(older)
    await older.start()
    await older.attached()
    await older.stop()

    third = await machine.client()
    await third.attached()
    assert third.said["sess-1"]["queued"] == 0 and third.entry().queue == []


def resumes(run: Run, clock: Clock) -> ResumeScheduler:
    """What the daemon has of this client's resumes, on a clock the test moves."""
    scheduler = run.hub.resumes = ResumeScheduler(run.hub, clock)
    scheduler.load()
    return scheduler


@pytest.mark.parametrize("pause", [0.0, 0.3], ids=["at once", "a moment later"])
async def test_a_resume_that_waits_for_its_terminal_at_the_stop_is_the_next_client_s(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, pause: float
) -> None:
    """It is on record as sent from the moment it is to go."""
    monkeypatch.setattr(carry_over, "POLL", 0.1)
    terminal, first = await idle(machine)
    clock, minute = Clock(1_800_000_000_000), 60_000
    await resumes(first, clock).set_request({"session_id": "sess-1", "at": clock() + 2 * minute})
    await first.stop()
    await terminal.hang_up()
    clock.now += 3 * minute

    second = await machine.client()
    scheduler = resumes(second, clock)
    scheduler.start()
    await until(lambda: second.entry().gate.locked(), "the resume, which waits for the bridge")
    second.hub.begin_close()
    await asyncio.sleep(pause)
    await scheduler.stop()
    await second.stop()

    clock.now += 2 * minute
    third = await machine.client()
    terminal.dial()
    await third.attached()
    scheduler = resumes(third, clock)
    scheduler.start()
    await until(lambda: taken(terminal) == [RESUME_PROMPT], "the resume")
    await scheduler.stop()


async def test_a_resume_that_falls_due_as_the_client_stops_stays_due(machine: Machine) -> None:
    _, client = await idle(machine)
    clock, minute = Clock(1_800_000_000_000), 60_000
    scheduler = resumes(client, clock)
    await scheduler.set_request({"session_id": "sess-1", "at": clock() + 2 * minute})
    clock.now += 3 * minute
    client.hub.begin_close()
    said = len(client.frames)
    await scheduler.tick()
    assert client.frames[said:] == [] and client.entry().session.resume is not None


@pytest.mark.parametrize("takes", [0.2, 60.0], ids=["a moment", "for ever"])
async def test_what_is_being_read_at_the_stop_is_said_once(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, takes: float
) -> None:
    """A pass has its rows off the file before it says what they are, and may hang there."""
    monkeypatch.setattr(mirror_module, "LAST_PASS_WAIT", 0.5)
    terminal, first = await at_work(machine, hooks=False)
    say, reading = first.mirror._apply_rows, asyncio.Event()

    async def slowly(*rows: Any) -> None:
        reading.set()
        await asyncio.sleep(takes)
        await say(*rows)

    monkeypatch.setattr(first.mirror, "_apply_rows", slowly)
    terminal.write(result("toolu_1", "3 passed"), words("All green.", "a1"))
    await reading.wait()
    await asyncio.wait_for(first.stop(), timeout=3)
    assert len(first.events("assistant_text")) == (1 if takes < 1 else 0)

    second = await machine.client()
    await second.attached()
    await until(lambda: second.entry().session.state == "idle", "the end of the turn")
    told = first.events("assistant_text") + second.events("assistant_text")
    assert [each["text"] for each in told] == ["All green."]
    assert endings(first) + endings(second) == ["completed"]


# ------------------------------------------------- what happened while no client ran


def done(run: Run) -> list[str]:
    """The commands this client has said the end of."""
    return [each["title"] for each in run.events("tool_call") if each["status"] == "succeeded"]


def up(run: Run) -> list[str]:
    """The prompts whose cards wait for an answer, by the ids the CLI gave them."""
    state = run.entry().shared
    return [] if state is None else list(state.by_channel)


@pytest.mark.parametrize("following", ["make deploy", "rm -rf build"], ids=["another", "the same"])
@pytest.mark.parametrize("bridge", ["at once", "late"])
async def test_a_prompt_that_was_answered_meanwhile_leaves_no_card(
    machine: Machine, bridge: str, following: str
) -> None:
    """The bridge keeps what it was given for the next client, a prompt that is still up as well."""
    terminal, first = await at_work(machine)
    await first.stop()
    if bridge == "late":
        await terminal.hang_up()
    terminal.write(result("toolu_1", "3 passed"), call("toolu_2", "rm -rf build"))
    terminal.asks_leave("perm-1", "rm -rf build")
    terminal.write(result("toolu_2", "gone"), call("toolu_3", following))
    terminal.asks_leave("perm-2", following)

    second = await machine.client()
    await until(lambda: done(second) == ["pytest -q", "rm -rf build"], "what the CLI did meanwhile")
    if bridge == "late":
        terminal.dial()
    await second.attached()
    await until(lambda: up(second) == ["perm-2"], "the card that is up")
    assert second.entry().session.state == "needs_approval"
    if bridge == "late":
        assert len(cards(second, "approval")) == 1, "the other one was never shown"


async def test_nor_does_it_over_two_restarts(machine: Machine) -> None:
    """The second client read how the command went, and the bridge dials the third."""
    terminal, first = await at_work(machine)
    await first.stop()
    await terminal.hang_up()
    terminal.write(result("toolu_1", "3 passed"), call("toolu_2", "rm -rf build"))
    terminal.asks_leave("perm-1", "rm -rf build")
    terminal.write(result("toolu_2", "gone"))
    second = await machine.client()
    await until(lambda: done(second) == ["pytest -q", "rm -rf build"], "what the CLI did meanwhile")
    await second.stop()

    third = await machine.client()
    terminal.dial()
    await third.attached()
    await asyncio.sleep(0.1)
    assert cards(third, "approval") == [] and third.entry().session.state == "running"


async def test_a_prompt_from_then_on_is_shown_whatever_ran_meanwhile(machine: Machine) -> None:
    """The same command needed no leave while no client ran."""
    terminal, first = await at_work(machine)
    await first.stop()
    terminal.write(result("toolu_1", "3 passed"))
    second = await machine.client()
    await second.attached()
    await until(lambda: done(second) == ["pytest -q"], "the end of the command")
    await asyncio.sleep(2 * shared.LATE_PROMPTS)
    terminal.write(call("toolu_2", "pytest -q"))
    terminal.asks_leave("perm-1", "pytest -q")
    await until(lambda: up(second) == ["perm-1"], "the card")


async def test_up_next_is_not_touched_until_the_bridge_has_dialled(machine: Machine) -> None:
    """The transcript is read at once, and may say before that the CLI is free."""
    terminal, first = await at_work(machine, hooks=False)
    await send(first, "m-1", "then the docs", mode="queue")
    await first.stop()
    await terminal.hang_up()
    terminal.write(result("toolu_1", "3 passed"), words("All green.", "a1"))

    second = await machine.client()
    await until(lambda: endings(second) == ["completed"], "the end of the turn")
    await asyncio.sleep(0.1)
    assert second.events("queue") == [] and second.entry().session.queued == 1
    terminal.dial()
    await until(lambda: taken(terminal) == ["then the docs"], "the message")


@pytest.mark.parametrize("meanwhile", ["its CLI is back", "the client stops"])
async def test_a_session_is_kept_if_something_happens_while_its_last_rows_are_read(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, meanwhile: str
) -> None:
    """Its CLI is in another session, as a hook has said."""
    terminal, first = await at_work(machine)
    await first.stop()
    await terminal.hang_up()
    second = await machine.client()

    async def read_out(session_id: str) -> None:
        if meanwhile == "the client stops":
            second.hub.begin_close()
        else:
            terminal.dial()
            await second.attached()

    monkeypatch.setattr(second.mirror, "read_out", read_out)
    assert await second.hub._left_meanwhile(second.entry())
    assert second.entry().shared is not None
    assert second.entry().session.control == "shared"
    assert second.entry().session.state == "running"


TASKS = [{"id": "t-1", "type": "subagent", "status": "running"}]


def woken(uuid: str) -> dict[str, Any]:
    """The row that wakes the CLI when a background task of its has ended."""
    told = (
        "<task-notification>\n<task-id>t-1</task-id>\n<status>completed</status>\n"
        "<result>Found it.</result>\n</task-notification>"
    )
    origin = {"kind": "task-notification"}
    row = prompt(told, uuid)
    return row | {"origin": origin}


async def test_a_background_task_that_ended_meanwhile_keeps_nothing_running(
    machine: Machine,
) -> None:
    """The `Stop` before it counted it, and no client heard the prompt that woke the CLI."""
    terminal, first = await at_work(machine)
    terminal.write(result("toolu_1", "started"), words("One is at it.", "a1"))
    await terminal.hook("Stop", background_tasks=TASKS)
    await until(lambda: getattr(first.entry().shared, "background", 0) == 1, "the count")
    await first.stop()
    terminal.write(woken("u2"), words("It found it. All done.", "a2"))

    second = await machine.client()
    await second.attached()
    await until(lambda: second.entry().session.state == "idle", "the end")
    assert endings(second) == ["completed"]


async def test_the_tasks_this_client_has_counted_stay_counted(machine: Machine) -> None:
    """The rows of a turn may be read after its `Stop`."""
    terminal, first = await idle(machine)
    await first.stop()
    second = await machine.client()
    await second.attached()
    await terminal.hook("UserPromptSubmit", prompt="look for it")
    await terminal.hook("Stop", background_tasks=TASKS)
    terminal.write(prompt("look for it", "u2"), words("One is at it.", "a2"))
    await until(lambda: second.events("assistant_text"), "the rows")
    await asyncio.sleep(0.1)
    assert second.entry().session.state == "running"


@pytest.mark.parametrize("gone", ["ended", "elsewhere"])
async def test_a_turn_ends_as_its_last_row_says_however_much_there_is_to_read(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, gone: str
) -> None:
    """A pass reads so much of a file and no more, and is a while away on a machine at work."""
    terminal, first = await at_work(machine)
    await first.stop()
    monkeypatch.setattr(tailing, "READ_CHUNK", 1000)
    monkeypatch.setattr(mirror_module, "TAIL_INTERVAL", 1.0)
    terminal.write(result("toolu_1", "x" * 900))
    terminal.write(*[call(f"toolu_{n}", "y" * 500) for n in range(2, 8)])
    terminal.write(*[result(f"toolu_{n}", "done") for n in range(2, 8)], words("All green.", "a1"))
    if gone == "ended":
        await terminal.ends()
    else:
        write_record(terminal.pid, "sess-2", updatedAt=int(time.time() * 1000) + 1000)

    second = await machine.client()
    await until(lambda: second.entry().shared is None, "the release")
    assert endings(second) == ["completed"]
    assert [each["text"] for each in second.events("assistant_text")] == ["All green."]
