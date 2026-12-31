"""`session.command` where something goes before the command and no turn shows it (amendment A85).

An app sends a command this way while it sees no turn. It cannot see that a terminal's Claude Code
compacts, nor that a message held for a turn is about to go out, so the device holds the command.
"""

from __future__ import annotations

from typing import Any

import pytest

from rc_client.errors import RcError
from rc_client.ids import block_uuid
from rc_client.models import Command
from rc_client.sessions import shared as shared_module
from rc_client.sessions import typist
from rc_client.sessions.hub import SessionEntry
from rc_client.sessions.queue import hold
from rc_client.sessions.shared import pending_item
from tests.helpers import drained
from tests.test_queued_commands import COMPACT, Driven, driven
from tests.test_shared_commands import KEEP, Attached, Silent, attach, clock
from tests.test_shared_steering import Later
from tests.test_typist_in_turn import BoxTerminal

__all__ = ["attach", "clock", "driven"]

WAIT = ("conflict", "wait for the turn to finish")


async def run(session: Attached | Driven, line: str) -> dict[str, Any]:
    name, _, argument = line.partition(" ")
    asked = {"session_id": "sess-1", "id": f"id of {line}", "name": name, "argument": argument}
    return await session.hub.command(asked)


async def refused(session: Attached | Driven, line: str) -> tuple[str, str]:
    with pytest.raises(RcError) as caught:
        await run(session, line)
    return caught.value.code, caught.value.message


# --------------------------------------------------------------- in a terminal


async def test_it_goes_behind_what_waits_for_a_compaction(attach: Any, clock: Later) -> None:
    cli = await attach()
    await run(cli, KEEP)
    clock.ahead = typist.ECHO_WINDOW + 15
    assert (await cli.send("then the tests"))["accepted"] == "queued"
    cli.entry.session.archived = True
    assert (cli.entry.session.state, await run(cli, "/tidy notes.md")) == ("idle", {})
    assert cli.entry.session.archived is False
    [message, command] = cli.harness.events("queue")[-1]["pending"]
    assert message["text"] == "then the tests"
    assert (command["id"], command["text"]) == ("id of /tidy notes.md", "/tidy notes.md")

    await cli.row(KEEP)
    await cli.reads()
    assert (cli.terminal.sent, cli.injected()) == ([KEEP], ["then the tests"])
    [(message_id, _)] = cli.harness.attachment.injected
    await cli.hub.shared.echo_delivered(cli.entry, message_id)
    await cli.reads(running=True)
    await cli.reads()
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP, "/tidy notes.md"], [])
    rows = [("user_message", text) for text in (KEEP, "then the tests", "/tidy notes.md")]
    assert cli.rows() == rows
    bubble = cli.harness.events("user_message")[-1]
    assert bubble["block_id"] == block_uuid("id of /tidy notes.md")


async def test_a_second_one_waits_until_the_cli_is_through_with_the_first(
    attach: Any, clock: Later
) -> None:
    cli = await attach()
    await run(cli, KEEP)
    clock.ahead = typist.ECHO_WINDOW + 15
    assert await run(cli, "/tidy") == {}
    assert await run(cli, "/tidy") == {}
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP], ["/tidy"])
    await cli.row(KEEP)
    await cli.reads()
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP, "/tidy"], [])


async def test_it_goes_behind_one_that_waits_for_the_keyboard(attach: Any) -> None:
    cli = await attach(BoxTerminal(in_turn=False, idle_for=0.2))
    assert (await cli.send(KEEP, "queue"))["accepted"] == "queued"
    assert await run(cli, "/tidy") == {}
    assert (cli.terminal.typed, cli.waiting()) == ([], [KEEP, "/tidy"])
    cli.terminal.idle_for = 5.0
    await cli.reads()
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP], ["/tidy"])


async def test_it_waits_for_a_command_of_the_person_s_own(attach: Any, clock: Later) -> None:
    """Whether that starts a turn is not known for a moment."""
    cli = await attach()
    await cli.hook("prompt", "command")
    assert (cli.entry.session.turn, await run(cli, KEEP)) == (None, {})
    assert (cli.terminal.typed, cli.waiting()) == ([], [KEEP])
    clock.ahead = shared_module.PROMPT_GUARD
    await cli.reads()
    assert cli.terminal.sent == [KEEP]


async def test_it_waits_for_one_whose_row_nobody_knew(attach: Any, clock: Later) -> None:
    """A turn has begun since and is over, and the terminal still counts as typed into."""
    cli = await attach()
    await run(cli, "/tidy")
    await cli.reads(running=True)
    await cli.reads()
    assert await run(cli, KEEP) == {}
    assert (cli.terminal.sent, cli.waiting()) == (["/tidy"], [KEEP])
    clock.ahead = typist.ECHO_WINDOW
    await cli.reads()
    assert cli.terminal.sent == ["/tidy", KEEP]


async def test_a_message_the_turn_did_not_take_goes_first(attach: Any, clock: Later) -> None:
    """Escape ended the turn, and what was steered into it goes in now."""
    cli = await attach()
    await cli.hook("prompt", "person")
    assert await cli.send("mind the names") == {"accepted": "steered"}
    clock.ahead = shared_module.PROMPT_GUARD
    await cli.hub.shared.tick(cli.entry, False)
    assert (cli.entry.session.turn, await run(cli, KEEP)) == (None, {})
    await drained(cli.entry)
    assert (cli.injected(), cli.terminal.sent) == (["mind the names"], [])
    assert cli.waiting() == [KEEP]


async def test_it_is_refused_while_a_turn_is_shown(attach: Any) -> None:
    """Subagents hold the turn open, and the CLI is idle for all that is known of its turn."""
    cli = await attach(works=True)
    assert await refused(cli, KEEP) == WAIT
    await cli.reads(working=True)
    assert await run(cli, KEEP) == {}
    assert await refused(cli, "/tidy") == WAIT
    assert (cli.terminal.sent, cli.waiting()) == ([KEEP], [])


async def test_what_is_known_not_to_run_in_a_terminal_is_not_held(attach: Any) -> None:
    cli = await attach()
    await run(cli, KEEP)
    assert (await refused(cli, "/dance"))[0] == "not_found"
    assert (await refused(cli, "/tidy one\ntwo"))[0] == "bad_request"
    cli.harness.attachment.claude_version = "2.1.338"
    assert await refused(cli, "/compact") == ("unsupported", typist.TOO_OLD_TO_WAIT)
    assert cli.waiting() == []


async def test_somebody_at_the_keyboard_is_still_the_reply(attach: Any) -> None:
    """Nothing is before it, and the person who sent it may be the one who types."""
    cli = await attach(BoxTerminal(in_turn=False, idle_for=0.2))
    assert await refused(cli, KEEP) == ("conflict", typist.BUSY)
    assert cli.waiting() == []


async def test_a_terminal_that_falls_silent_is_the_reply_and_the_row_its_own(attach: Any) -> None:
    cli = await attach(Silent(in_turn=False))
    assert await refused(cli, KEEP) == ("conflict", "the terminal did not answer in time")
    assert cli.rows() == []
    assert (await cli.send("then the tests"))["accepted"] == "queued"
    assert await cli.row(KEEP) is True
    await cli.reads()
    assert cli.rows() == [("user_message", KEEP), ("user_message", "then the tests")]


async def test_one_that_never_had_a_row_is_not_drawn_when_the_next_is_given_up(
    attach: Any, clock: Later, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = await attach(Silent(in_turn=False))
    await refused(cli, KEEP)
    assert await run(cli, "/tidy") == {}

    async def without(entry: SessionEntry) -> list[Command]:
        return []

    monkeypatch.setattr(cli.hub, "agents_commands", without)
    clock.ahead = typist.ECHO_WINDOW + typist.LATE_ECHO + 1
    await cli.reads()
    why = "/tidy is not a command this session offers"
    assert cli.rows() == [("user_message", "/tidy"), ("error", why)]


# --------------------------------------------- in a session the device drives


async def test_it_goes_behind_a_message_that_is_about_to_go_out(driven: Driven) -> None:
    await driven.works()
    await driven.send("second", "queue")
    await driven.agent.finish()
    driven.entry.session.archived = True
    assert (driven.entry.session.turn, await run(driven, COMPACT)) == (None, {})
    assert driven.entry.session.archived is False
    await drained(driven.entry)
    assert (driven.agent.sent, driven.ran()) == (["first", "second"], [])
    [entry] = driven.events("queue")[-1]["pending"]
    assert (entry["id"], entry["text"]) == (f"id of {COMPACT}", COMPACT)
    await driven.finish()
    assert (driven.ran(), driven.waiting()) == ([("compact", "keep the plan")], [])


async def test_a_message_a_terminal_left_behind_goes_out_first(driven: Driven) -> None:
    """Nothing has begun since that would end and ask for the next one."""
    hold(driven.entry.queue, pending_item("left behind", "r-0"), None)
    assert await run(driven, COMPACT) == {}
    await drained(driven.entry)
    assert (driven.agent.sent, driven.waiting()) == (["left behind"], [COMPACT])


async def test_it_waits_for_an_agent_at_work_that_no_turn_shows(driven: Driven) -> None:
    driven.agent._busy = True
    assert await run(driven, COMPACT) == {}
    assert await run(driven, COMPACT) == {}
    assert (driven.ran(), driven.waiting()) == ([], [COMPACT])
    await driven.finish()
    assert driven.ran() == [("compact", "keep the plan")]


async def test_a_turn_that_is_shown_refuses_it_as_before(driven: Driven) -> None:
    await driven.works()
    assert await refused(driven, COMPACT) == WAIT
    assert driven.waiting() == []


@pytest.mark.parametrize(
    ("line", "code"), [("/dance", "not_found"), ("/context of the last turn", "bad_request")]
)
async def test_what_is_known_not_to_run_is_not_held(driven: Driven, line: str, code: str) -> None:
    driven.agent._busy = True
    assert (await refused(driven, line))[0] == code
    assert driven.waiting() == []


async def test_one_that_only_looks_is_answered_all_the_same(driven: Driven) -> None:
    driven.agent._busy = True
    assert await run(driven, "/status") == {}
    assert (driven.waiting(), len(driven.events("tool_call"))) == ([], 1)
