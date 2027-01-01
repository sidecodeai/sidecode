"""Amendment A85 in a terminal: a command sent while Claude Code works is typed in its turn.

A hook hands a message over at a turn's end; a command has to be typed, which takes an idle CLI and
a keyboard nobody is using.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from rc_client.agents.claude import initialize
from rc_client.agents.claude.commands import COMPACT as OURS
from rc_client.errors import RcError
from rc_client.ids import block_uuid
from rc_client.models import Command
from rc_client.sessions import command_lines, held_commands, typist
from rc_client.sessions import shared as shared_module
from rc_client.sessions.attach import TurnHook
from rc_client.sessions.hub import SessionEntry
from rc_client.sessions.ptys import TerminalSilent, TerminalState
from tests.helpers import tick
from tests.test_claude_command_lists import answered
from tests.test_queued_commands import Agent
from tests.test_shared_control import FakeAttachment
from tests.test_shared_steering import Later
from tests.test_typed_commands import COMPACT, TIDY
from tests.test_typist import Harness
from tests.test_typist_in_turn import BoxTerminal

KEEP = "/compact keep the plan"


class Attached:
    """A session of somebody's terminal, whose Claude Code runs the device's hooks."""

    def __init__(self, harness: Harness, entry: SessionEntry, terminal: BoxTerminal) -> None:
        self.harness = harness
        self.hub = harness.hub
        self.entry = entry
        self.terminal = terminal

    async def send(self, text: str, mode: str = "auto", **more: Any) -> dict[str, Any]:
        params = {"session_id": "sess-1", "id": f"id of {text}", "text": text, "mode": mode}
        return await self.hub.send({**params, **more})

    async def refused(self, text: str, mode: str = "auto") -> tuple[str, str]:
        with pytest.raises(RcError) as caught:
            await self.send(text, mode)
        return caught.value.code, caught.value.message

    async def remove(self, text: str) -> None:
        """An app takes an entry out of Up next, to be rid of it or to edit it."""
        await self.hub.queue_remove({"session_id": "sess-1", "queued_id": f"id of {text}"})

    async def leaves(self, control: str = "none") -> None:
        """The person quits Claude Code there."""
        await self.hub.shared.closed(self.entry, self.harness.attachment, control)

    async def opens(self, terminal: BoxTerminal, version: str = "2.1.358", pid: int = 4242) -> None:
        """The session has a Claude Code in this terminal from now on."""
        self.terminal = terminal
        self.harness.attachment = FakeAttachment()
        self.harness.attachment.claude_version, self.harness.attachment.pid = version, pid
        terminal.pid = pid
        await self.harness.attach(terminal)

    async def hook(self, event: str, kind: str = "") -> Any:
        return await self.hub.attach_turn(TurnHook("sess-1", event, kind))

    async def reads(self, running: bool = False, **more: Any) -> None:
        """The transcript is read: whether it shows a turn."""
        await tick(self.hub, self.entry, running, **more)

    async def row(self, text: str) -> bool:
        """The transcript has the row of a command."""
        return await self.hub.shared.typed_command(self.entry, text)

    def typed(self) -> list[str]:
        """What went into the prompt box, without the keys that draw it anew or send it."""
        keys = (typist.REDRAW, typist.ENTER, typist.ESCAPE)
        return [data for data in self.terminal.typed if data not in keys]

    def injected(self) -> list[str]:
        return [text for _, text in self.harness.attachment.injected]

    def waiting(self) -> list[str]:
        return [str(item["text"]) for item in self.entry.queue]

    def told(self) -> list[tuple[str, Any]]:
        """The bubbles, the errors and what waits, in the order an app hears of them."""
        shown = {"user_message": "text", "error": "message", "queue": "pending"}
        events = [frame["event"] for frame in self.harness.frames if "event" in frame]
        lines = [(event["kind"], event) for event in events]
        return [(kind, event[shown[kind]]) for kind, event in lines if kind in shown]

    def rows(self) -> list[tuple[str, str]]:
        """The bubbles and the errors alone."""
        return [line for line in self.told() if line[0] != "queue"]


class Reader:
    """The transcripts' reader, which is asked to look again after so many seconds."""

    def __init__(self) -> None:
        self.asked: list[float] = []

    def read_soon(self) -> None:
        return None

    def settle_soon(self, session_id: str, delay: float) -> None:
        self.asked.append(delay)

    async def read_out(self, session_id: str) -> None:
        return None


@pytest.fixture
async def attach(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    async def asked(*argv: str, **how: Any) -> Any:
        return answered(TIDY, COMPACT)

    monkeypatch.setattr(initialize, "run_helper", asked)
    monkeypatch.setattr(typist, "REDRAW_TIMEOUT", 0.1)
    monkeypatch.setattr(typist, "POLL_INTERVAL", 0.01)
    harness = Harness(tmp_path)
    harness.attachment.claude_version = "2.1.358"

    async def attached(terminal: BoxTerminal | None = None, *, works: bool = False) -> Attached:
        terminal = terminal or BoxTerminal(in_turn=False)
        terminal.tool_batch = True
        cli = Attached(harness, await harness.attach(terminal), terminal)
        if works:
            await cli.reads(running=True)
        return cli

    yield attached
    harness.close()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Later:
    later = Later()
    for module in (shared_module, held_commands, typist):
        monkeypatch.setattr(module, "time", later)
    return later


Attach = Callable[..., Any]


# ----------------------------------------------------------------- an idle CLI


async def test_a_command_is_typed_at_once_into_an_idle_cli(attach: Attach) -> None:
    cli = await attach()
    cli.entry.session.archived = True
    assert await cli.send(KEEP) == {"accepted": "sent"}
    assert (cli.terminal.sent, cli.injected(), cli.waiting()) == ([KEEP], [], [])
    assert cli.entry.session.archived is False
    [bubble] = cli.harness.events("user_message")
    assert (bubble["block_id"], bubble["text"]) == (block_uuid(f"id of {KEEP}"), KEEP)
    assert (cli.harness.events("queue"), cli.entry.session.title) == ([], "")


async def test_one_to_be_queued_is_typed_at_once_as_well(attach: Attach) -> None:
    cli = await attach()
    queued = await cli.send(KEEP, "queue")
    assert queued == {"accepted": "queued", "queued_id": f"id of {KEEP}"}
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP], [])


async def test_what_cannot_be_typed_now_is_the_reply(attach: Attach) -> None:
    cli = await attach(BoxTerminal(in_turn=False, idle_for=0.2))
    assert await cli.refused(KEEP) == ("conflict", typist.BUSY)
    assert (cli.waiting(), cli.rows()) == ([], [])


@pytest.mark.parametrize("mode", ["auto", "queue", "interrupt"])
async def test_a_line_no_terminal_takes_is_refused_and_not_held(attach: Attach, mode: str) -> None:
    cli = await attach(works=True)
    assert (await cli.refused("/tidy one\ntwo", mode))[0] == "bad_request"
    assert (cli.waiting(), cli.terminal.typed) == ([], [])


async def test_a_terminal_the_device_cannot_type_into_holds_nothing(attach: Attach) -> None:
    cli = await attach(works=True)
    cli.hub.ptys.clear()
    assert (await cli.refused(KEEP))[0] == "conflict"
    assert cli.waiting() == []


# --------------------------------------------------------------- a CLI at work


@pytest.mark.parametrize("mode", ["auto", "queue"])
async def test_a_command_waits_for_the_turn_s_end(attach: Attach, mode: str) -> None:
    cli = await attach(works=True)
    queued = await cli.send(KEEP, mode)
    assert queued == {"accepted": "queued", "queued_id": f"id of {KEEP}"}
    [shown] = cli.harness.events("queue")[-1]["pending"]
    assert shown == {"id": f"id of {KEEP}", "text": KEEP, "ts": cli.entry.queue[0]["ts"]}
    await cli.reads(running=True)
    assert (cli.terminal.typed, cli.rows()) == ([], [])

    await cli.reads()
    assert (cli.terminal.sent, cli.rows()) == ([KEEP], [("user_message", KEEP)])
    assert cli.harness.events("queue")[-1]["pending"] == []


async def test_subagents_at_work_hold_no_command_back(attach: Attach) -> None:
    cli = await attach(works=True)
    await cli.send(KEEP)
    await cli.reads(working=True)
    assert (cli.terminal.sent, cli.entry.session.state) == ([KEEP], "running")


async def test_a_command_goes_behind_what_waits_already(attach: Attach) -> None:
    cli = await attach(works=True)
    await cli.send("later", "queue")
    # The turn's end has been read, and what it held has not gone out yet.
    cli.entry.shared.running = False
    assert (await cli.send(KEEP))["accepted"] == "queued"
    assert (cli.injected(), cli.terminal.sent, cli.waiting()) == (["later"], [], [KEEP])


async def test_no_hook_hands_a_command_over_nor_what_stands_behind_it(attach: Attach) -> None:
    cli = await attach()
    await cli.hook("prompt", "person")
    await cli.send(KEEP, "queue")
    await cli.send("then the tests", "queue")
    assert await cli.hook("batch") == {}
    await cli.hook("stop")
    assert (cli.injected(), cli.waiting()) == ([], [KEEP, "then the tests"])

    await cli.reads()
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP], ["then the tests"])


async def test_a_steered_message_goes_in_all_the_same(attach: Attach) -> None:
    cli = await attach()
    await cli.hook("prompt", "person")
    await cli.send(KEEP)
    assert await cli.send("mind the names") == {"accepted": "steered"}
    assert "mind the names" in (await cli.hook("batch"))["context"]

    assert await cli.send("and the dates") == {"accepted": "steered"}
    await cli.hook("stop")
    assert (cli.injected(), cli.waiting()) == (["and the dates"], [KEEP])


async def test_a_steer_the_turn_left_goes_before_the_command(attach: Attach) -> None:
    """Escape ends a turn without its `Stop` hook."""
    cli = await attach(works=True)
    await cli.hook("prompt", "person")
    await cli.send(KEEP)
    await cli.send("mind the names")
    cli.entry.shared.prompted_at -= shared_module.PROMPT_GUARD
    await cli.reads()
    assert (cli.injected(), cli.terminal.sent) == (["mind the names"], [])


async def test_one_no_longer_offered_is_drawn_with_the_reason(
    attach: Attach, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = await attach(works=True)
    await cli.send("/tidy notes.md")
    await cli.send("then the tests", "queue")

    async def without(entry: SessionEntry) -> list[Any]:
        return []

    monkeypatch.setattr(cli.hub, "agents_commands", without)
    await cli.reads()
    why = "/tidy is not a command this session offers"
    shown = [("user_message", "/tidy notes.md"), ("error", why), ("user_message", "then the tests")]
    assert cli.rows() == shown
    assert (cli.typed(), cli.injected()) == ([], ["then the tests"])


async def test_an_interrupt_presses_escape_and_types_the_command_next(attach: Attach) -> None:
    cli = await attach(BoxTerminal(), works=True)
    await cli.send("later", "queue")
    assert (await cli.send(KEEP, "interrupt"))["accepted"] == "queued"
    assert (cli.terminal.typed, cli.terminal.escaped_turn) == ([typist.ESCAPE], True)
    assert cli.waiting() == [KEEP, "later"]
    await cli.reads()
    assert (cli.terminal.sent, cli.injected(), cli.waiting()) == ([KEEP], [], ["later"])


async def test_an_interrupt_of_an_idle_cli_types_the_command(attach: Attach) -> None:
    cli = await attach(works=True)
    await cli.send("later", "queue")
    # The turn's end has been read, and what it held has not gone out yet.
    cli.entry.shared.running = False
    assert await cli.send(KEEP, "interrupt") == {"accepted": "sent"}
    assert (cli.terminal.sent, typist.ESCAPE in cli.terminal.typed) == ([KEEP], False)
    assert cli.waiting() == ["later"]


async def test_a_stopped_turn_is_looked_at_again_when_its_hook_s_word_lapses(
    attach: Attach, clock: Later
) -> None:
    """No hook tells of an Escape, and a batch of tool calls counts as a turn for a moment."""
    reader = Reader()
    cli = await attach(BoxTerminal(), works=True)
    cli.hub.shared.reader = reader
    await cli.hook("batch")
    await cli.send(KEEP, "interrupt")
    await cli.reads()
    assert (cli.terminal.sent, reader.asked) == ([], [shared_module.PROMPT_GUARD])
    clock.ahead = shared_module.PROMPT_GUARD
    await cli.reads()
    assert cli.terminal.sent == [KEEP]


async def test_an_interrupt_is_refused_where_stop_is(attach: Attach) -> None:
    cli = await attach(works=True)
    asks = {"request_id": "ch-1", "tool_name": "Bash", "description": "run", "input_preview": "{}"}
    await cli.hub.shared.permission_request(cli.entry, asks)
    assert await cli.refused(KEEP, "interrupt") == ("conflict", typist.ANSWER_FIRST)
    assert (cli.waiting(), cli.terminal.typed) == ([], [])


async def test_a_command_waits_for_the_usage_limit_to_reset(attach: Attach) -> None:
    cli = await attach()
    cli.entry.shared.limit_until_ms = cli.hub.shared.clock() + 60_000
    assert (await cli.send(KEEP))["accepted"] == "queued"
    await cli.reads()
    assert (cli.terminal.typed, cli.waiting()) == ([], [KEEP])
    cli.entry.shared.limit_until_ms = None
    await cli.reads()
    assert cli.terminal.sent == [KEEP]


# ------------------------------------------------- what stands behind a command


async def test_what_stands_behind_a_compaction_waits_until_it_is_done(
    attach: Attach, clock: Later
) -> None:
    """Claude Code writes the command's row when the conversation has been summarised."""
    cli = await attach(works=True)
    await cli.send(KEEP)
    await cli.send("then the tests", "queue")
    await cli.reads()
    clock.ahead = 300.0
    await cli.reads()
    assert (await cli.send("and the docs"))["accepted"] == "queued"
    assert (cli.injected(), cli.waiting()) == ([], ["then the tests", "and the docs"])

    assert await cli.row(KEEP) is True
    await cli.reads()
    assert (cli.injected(), cli.waiting()) == (["then the tests"], ["and the docs"])
    assert cli.rows() == [("user_message", KEEP), ("user_message", "then the tests")]


async def test_it_does_not_wait_for_good(attach: Attach, clock: Later) -> None:
    cli = await attach(works=True)
    await cli.send("/tidy")
    await cli.send("then the tests", "queue")
    await cli.reads()
    clock.ahead = typist.ECHO_WINDOW - 1
    await cli.reads()
    assert cli.injected() == []
    clock.ahead = typist.ECHO_WINDOW + 1
    await cli.reads()
    assert cli.injected() == ["then the tests"]


async def test_a_turn_begun_since_tells_that_the_command_is_over(attach: Attach) -> None:
    """Its row came by a name nobody knew."""
    cli = await attach()
    await cli.send(KEEP)
    await cli.send("then the tests", "queue")
    cli.entry.shared.typed = None
    await cli.reads()
    assert cli.injected() == []
    await cli.reads(running=True)
    await cli.reads()
    assert cli.injected() == ["then the tests"]


async def test_a_bridge_that_registers_again_knows_of_the_command(attach: Attach) -> None:
    cli = await attach()
    await cli.send(KEEP)
    await cli.opens(cli.terminal)
    assert (await cli.send("then the tests"))["accepted"] == "queued"
    assert await cli.row(KEEP) is True
    await cli.reads()
    assert cli.injected() == ["then the tests"]


async def test_a_command_left_by_its_terminal_runs_in_the_device_s_process(attach: Attach) -> None:
    cli = await attach(works=True)
    await cli.send(KEEP)
    await cli.leaves()
    agent = Agent(cli.entry)
    cli.entry.runner, cli.entry.session.control = agent, "remote"
    await cli.send("then the tests")
    assert [name for name, _, _ in agent.commands_run] == ["compact"]
    assert (agent.sent, cli.waiting()) == (["then the tests"], [])


async def test_one_held_in_the_device_s_process_is_typed_by_its_name_in_a_terminal(
    attach: Attach,
) -> None:
    """The person's own `/tidy` is `/user:tidy` there (A80)."""
    cli = await attach()
    await cli.leaves("remote")
    agent = Agent(cli.entry)
    agent.listed = [Command("user:tidy", "Tidy", argument="[file]", aliases=["tidy"])]
    cli.entry.runner = agent
    await cli.send("first")
    await cli.send("/user:tidy notes.md")
    cli.entry.runner = None
    await cli.opens(BoxTerminal(in_turn=False))
    await cli.reads()
    assert (cli.terminal.sent, cli.waiting()) == (["/tidy notes.md"], [])


# -------------------------------------------------------- a terminal in use


async def test_a_command_waits_while_somebody_types(attach: Attach) -> None:
    cli = await attach(BoxTerminal(in_turn=False, idle_for=0.2), works=True)
    await cli.send(KEEP)
    told = cli.told()
    await cli.reads()
    await cli.reads()
    assert (cli.terminal.typed, cli.waiting(), cli.told()) == ([], [KEEP], told)

    cli.terminal.idle_for = 5.0
    await cli.reads()
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP], [])


async def test_after_a_minute_it_is_given_up_and_the_queue_goes_on(
    attach: Attach, clock: Later
) -> None:
    cli = await attach(BoxTerminal(in_turn=False, idle_for=0.2), works=True)
    await cli.send(KEEP)
    await cli.send("then the tests", "queue")
    await cli.reads()
    clock.ahead = held_commands.IN_USE_LIMIT - 1
    await cli.reads()
    assert (cli.waiting(), cli.rows()) == ([KEEP, "then the tests"], [])

    clock.ahead = held_commands.IN_USE_LIMIT + 1
    await cli.reads()
    given_up = [("user_message", KEEP), ("error", typist.BUSY)]
    assert cli.rows() == [*given_up, ("user_message", "then the tests")]
    [reason] = cli.harness.events("error")
    assert reason["code"] == "conflict"
    assert (cli.terminal.typed, cli.injected()) == ([], ["then the tests"])


async def test_a_turn_meanwhile_begins_the_minute_anew(attach: Attach, clock: Later) -> None:
    cli = await attach(BoxTerminal(in_turn=False, idle_for=0.2), works=True)
    await cli.send(KEEP)
    await cli.reads()
    clock.ahead = 50.0
    await cli.reads(running=True)
    clock.ahead = 100.0
    await cli.reads()
    assert (cli.waiting(), cli.rows()) == ([KEEP], [])


async def test_words_left_in_the_prompt_box_are_typed_behind_once(
    attach: Attach, clock: Later
) -> None:
    cli = await attach(BoxTerminal(in_turn=False, box="fix the"), works=True)
    await cli.send(KEEP)
    told = cli.told()
    await cli.reads()
    assert (cli.terminal.box, cli.waiting(), cli.told()) == ("fix the", [KEEP], told)
    typed = len(cli.terminal.typed)
    clock.ahead, cli.terminal.idle_for = 10.0, 15.0
    await cli.reads()
    assert len(cli.terminal.typed) == typed

    # They have sent them.
    clock.ahead, cli.terminal.idle_for, cli.terminal.box = 20.0, 4.0, ""
    await cli.reads()
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP], [])


async def test_no_letter_goes_into_a_dialog_somebody_left_open(attach: Attach) -> None:
    cli = await attach(BoxTerminal(in_turn=False, dialog=True), works=True)
    await cli.send(KEEP)
    await cli.reads()
    assert (cli.typed(), cli.waiting()) == ([], [KEEP])


async def test_nor_into_one_that_opens_while_the_list_is_asked_for(
    attach: Attach, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude Code is started for the list, which can take seconds."""
    cli = await attach(works=True)
    await cli.send("/tidy notes.md")
    known = cli.hub.agents_commands

    async def slowly(entry: SessionEntry) -> list[Command]:
        listed: list[Command] = await known(entry)
        cli.terminal.dialog = True
        return listed

    monkeypatch.setattr(cli.hub, "agents_commands", slowly)
    await cli.reads()
    assert (cli.typed(), cli.waiting()) == ([], ["/tidy notes.md"])


@pytest.mark.parametrize("closed", [True, False], ids=["closed before", "still open"])
@pytest.mark.parametrize("used", [True, False], ids=["in use", "words in it"])
async def test_what_was_seen_of_one_terminal_does_not_count_in_the_next(
    attach: Attach, clock: Later, used: bool, closed: bool
) -> None:
    """In use means the keyboard there, and the words are those in its prompt box."""
    before = BoxTerminal(in_turn=False, idle_for=0.2) if used else BoxTerminal(in_turn=False)
    before.box = "" if used else "fix the"
    cli = await attach(before, works=True)
    await cli.send(KEEP)
    await cli.reads()
    assert cli.waiting() == [KEEP]

    clock.ahead = 600.0
    if closed:
        await cli.leaves()
    await cli.opens(BoxTerminal(in_turn=False, idle_for=0.2 if used else 700.0), pid=4243)
    await cli.reads()
    if used:
        assert (cli.waiting(), cli.rows()) == ([KEEP], [])
    else:
        assert (cli.waiting(), cli.terminal.sent) == ([], [KEEP])


# ------------------------------------------- removed or edited while it is tried


class Looked(BoxTerminal):
    """Something happens as the device looks at its prompt box for the first time."""

    def __init__(self, meanwhile: Callable[[], Awaitable[Any]], **known: Any) -> None:
        super().__init__(in_turn=False, **known)
        self.meanwhile: Callable[[], Awaitable[Any]] | None = meanwhile

    async def keys(self, data: str, clear: bool = False) -> TerminalState:
        meanwhile, self.meanwhile = self.meanwhile, None
        if meanwhile is not None:
            assert data == typist.REDRAW, "a letter went before the look"
            await meanwhile()
        return await super().keys(data, clear)


@pytest.mark.parametrize("dialog", [False, True], ids=["prompt free", "picker open"])
async def test_one_removed_while_it_is_tried_does_not_run(attach: Attach, dialog: bool) -> None:
    cli = await attach(Looked(lambda: cli.remove(KEEP), dialog=dialog), works=True)
    await cli.send(KEEP)
    await cli.send("then the tests", "queue")
    await cli.reads()
    assert (cli.typed(), cli.waiting()) == ([], [])
    assert cli.rows() == [("user_message", "then the tests")]


async def test_one_edited_while_it_is_tried_runs_in_its_new_words(attach: Attach) -> None:
    edited: list[asyncio.Task[Any]] = []

    async def edit() -> None:
        [held] = cli.entry.queue
        await cli.remove(KEEP)
        again = cli.send("/compact keep the names", "queue", queue_ts=held["ts"])
        edited.append(asyncio.create_task(again))

    cli = await attach(Looked(edit), works=True)
    await cli.send(KEEP)
    await cli.reads()
    assert (await edited[0])["accepted"] == "queued"
    assert (cli.terminal.sent, cli.waiting()) == (["/compact keep the names"], [])
    assert cli.rows() == [("user_message", "/compact keep the names")]


async def test_a_message_put_back_before_it_goes_first(attach: Attach) -> None:
    """Claude Code had taken an older one for data, and the transcript says so only now (A51)."""

    async def put_back() -> None:
        first = {"id": "r-0", "text": "the older one", "ts": cli.entry.queue[0]["ts"] - 1}
        cli.entry.queue.insert(0, first)

    cli = await attach(Looked(put_back), works=True)
    await cli.send(KEEP)
    await cli.reads()
    assert (cli.injected(), cli.typed(), cli.waiting()) == (["the older one"], [], [KEEP])


# --------------------------------------------------- what is not known to have run


class Silent(BoxTerminal):
    """It falls silent as Enter is pressed for the first time."""

    answers = False

    async def keys(self, data: str, clear: bool = False) -> TerminalState:
        state = await super().keys(data, clear)
        if data.endswith(typist.ENTER) and not self.answers:
            self.answers = True
            raise TerminalSilent
        return state


NO_ANSWER = [("user_message", KEEP), ("error", "the terminal did not answer in time")]


async def test_one_that_may_have_run_is_not_typed_again(attach: Attach, clock: Later) -> None:
    cli = await attach(Silent(in_turn=False), works=True)
    await cli.send(KEEP)
    await cli.send("then the tests", "queue")
    await cli.reads()
    assert (cli.rows(), cli.waiting()) == (NO_ANSWER, ["then the tests"])
    clock.ahead = typist.ECHO_WINDOW + typist.LATE_ECHO + 1
    await cli.reads()
    assert (len(cli.typed()), cli.injected()) == (1, ["then the tests"])


async def test_one_that_did_run_is_drawn_once_and_the_queue_waited_for_it(attach: Attach) -> None:
    cli = await attach(Silent(in_turn=False), works=True)
    await cli.send(KEEP)
    await cli.send("/tidy", "queue")
    await cli.reads()
    assert (cli.rows(), cli.waiting()) == (NO_ANSWER, ["/tidy"])
    assert await cli.row(KEEP) is True
    await cli.reads()
    assert cli.rows() == [*NO_ANSWER, ("user_message", "/tidy")]
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP, "/tidy"], [])


@pytest.mark.parametrize("held_up", [False, True], ids=["drawn", "being drawn"])
async def test_one_whose_row_came_has_run_whatever_the_script_made_of_it(
    attach: Attach, monkeypatch: pytest.MonkeyPatch, held_up: bool
) -> None:
    class Reused(BoxTerminal):
        """The person begins another command while the script still looks at the box."""

        def _press(self, data: str) -> None:
            super()._press(data)
            if data == typist.ENTER and self.sent == ["/tidy"]:
                self.box = "/other"
                rows.append(asyncio.ensure_future(cli.row("/tidy")))

    rows: list[asyncio.Future[bool]] = []
    cli = await attach(Reused(in_turn=False), works=True)
    await cli.send("/tidy")
    publish, goes_out = cli.entry.channel.publish_queue, asyncio.Event()

    async def later(pending: list[dict[str, Any]]) -> None:
        await goes_out.wait()
        await publish(pending)

    if held_up:
        monkeypatch.setattr(cli.entry.channel, "publish_queue", later)
    await asyncio.wait_for(cli.reads(), 5)
    assert (len(cli.rows()), cli.waiting()) == (0 if held_up else 1, [])
    goes_out.set()
    assert [await row for row in rows] == [True]
    assert (cli.rows(), cli.waiting()) == ([("user_message", "/tidy")], [])


# ------------------------------------ the queue goes out before the command's row


LEFT = [("queue", []), ("user_message", KEEP)]


async def test_a_command_is_out_of_the_queue_before_it_is_drawn(attach: Attach) -> None:
    """Every app would show it twice otherwise: in the conversation and in Up next."""
    cli = await attach(works=True)
    await cli.send(KEEP)
    told = cli.told()
    await cli.reads()
    assert cli.told() == [*told, *LEFT]


async def test_so_it_is_where_its_row_is_read_first(attach: Attach) -> None:
    class Quick(BoxTerminal):
        """The row is read before the script looks at the box again, which can take a second."""

        async def keys(self, data: str, clear: bool = False) -> TerminalState:
            state = await super().keys(data, clear)
            if data == typist.ENTER:
                assert await cli.row(KEEP) is True
                assert cli.told() == [*told, *LEFT]
            return state

    cli = await attach(Quick(in_turn=False), works=True)
    await cli.send(KEEP)
    told = cli.told()
    await cli.reads()
    assert (cli.terminal.sent, cli.told()) == ([KEEP], [*told, *LEFT])


@pytest.mark.parametrize("ran", [False, True], ids=["not typed", "may have run"])
async def test_and_where_it_is_given_up(attach: Attach, ran: bool) -> None:
    cli = await attach(Silent(in_turn=False), works=True)
    await cli.send(KEEP)
    told = cli.told()
    if not ran:
        cli.harness.attachment.claude_version = "2.1.338"
    await cli.reads()
    reason = NO_ANSWER[1] if ran else ("error", typist.TOO_OLD_TO_WAIT)
    assert (bool(cli.typed()), cli.told()) == (ran, [*told, *LEFT, reason])


async def test_one_put_back_is_told_of_where_the_queue_went_out_without_it(attach: Attach) -> None:
    class Meanwhile(BoxTerminal):
        """An app removes the other entry while the command's letters stand behind some words."""

        async def keys(self, data: str, clear: bool = False) -> TerminalState:
            state = await super().keys(data, clear)
            if data == KEEP:
                await cli.remove("then the tests")
                assert cli.told()[-1] == ("queue", [])
            return state

    cli = await attach(Meanwhile(in_turn=False, box="fix the"), works=True)
    await cli.send(KEEP)
    await cli.send("then the tests", "queue")
    await cli.reads()
    [shown] = cli.harness.events("queue")[-1]["pending"]
    assert (shown["text"], cli.waiting(), cli.rows()) == (KEEP, [KEEP], [])


# ------------------------------------------------ a CLI that is too old for it


@pytest.mark.parametrize("mode", ["auto", "queue", "interrupt"])
async def test_no_command_waits_where_the_prompt_box_cannot_be_read(
    attach: Attach, mode: str
) -> None:
    """A picker left open would take its letters and the Enter."""
    cli = await attach(BoxTerminal(), works=True)
    cli.harness.attachment.claude_version = "2.1.338"
    assert await cli.refused(KEEP, mode) == ("unsupported", typist.TOO_OLD_TO_WAIT)
    assert (cli.waiting(), cli.terminal.typed) == ([], [])


@pytest.mark.parametrize("mode", ["auto", "interrupt"])
async def test_one_that_need_not_wait_there_is_typed(attach: Attach, mode: str) -> None:
    cli = await attach()
    cli.harness.attachment.claude_version = "2.1.338"
    assert await cli.send(KEEP, mode) == {"accepted": "sent"}
    assert cli.terminal.typed == [f"{KEEP}\r"]


async def test_one_that_was_held_elsewhere_is_given_up_there(attach: Attach) -> None:
    cli = await attach(works=True)
    await cli.send(KEEP)
    await cli.send("then the tests", "queue")
    await cli.leaves()
    await cli.opens(BoxTerminal(in_turn=False), "2.1.338")
    await cli.reads()
    given_up = [("user_message", KEEP), ("error", typist.TOO_OLD_TO_WAIT)]
    assert cli.rows() == [*given_up, ("user_message", "then the tests")]
    assert cli.terminal.typed == []


# ---------------------------------- while Claude Code has not told its commands


async def test_a_line_is_not_taken_for_words_then(
    attach: Attach, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The channel would carry it to the model."""

    async def too_slow(*argv: str, **how: Any) -> Any:
        raise TimeoutError

    monkeypatch.setattr(initialize, "run_helper", too_slow)
    cli = await attach(works=True)
    assert await cli.refused("/tidy notes.md", "queue") == ("conflict", command_lines.UNLISTED)
    assert cli.waiting() == []
    await cli.send("Run /tidy on the notes", "queue")
    await cli.send(KEEP, "queue")
    assert cli.waiting() == ["Run /tidy on the notes", KEEP]


async def test_one_that_is_held_waits_until_it_has(
    attach: Attach, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = await attach(works=True)
    await cli.send("/tidy notes.md")

    async def untold(entry: SessionEntry) -> list[Command]:
        return [OURS]

    with monkeypatch.context() as patch:
        patch.setattr(cli.hub, "agents_commands", untold)
        await cli.reads()
    assert (cli.waiting(), cli.rows()) == (["/tidy notes.md"], [])
    await cli.reads()
    assert (cli.terminal.sent, cli.waiting()) == (["/tidy notes.md"], [])
