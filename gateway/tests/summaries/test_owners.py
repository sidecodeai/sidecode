"""A74: a summary is one account's and one computer's, and nobody else is told anything of it."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from rc_gateway.mcp.tools.errors import ToolFailure

from .fakes import (
    DEVICE,
    OTHER_DEVICE,
    OWNER,
    SECOND,
    SESSION,
    THIRD,
    Rig,
    done,
    make_rig,
    overviews,
    row_of,
    settle,
    until,
)


def let_bob_in(rig: Rig) -> None:
    """A second account with a computer of its own."""
    rig.computers.add("bobs", "bob", "bobs-mac")
    rig.host.online.add("bobs")


async def test_the_other_accounts_and_sessions_keep_theirs(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    let_bob_in(rig)
    rig.open()
    rig.open(SECOND, username="bob", device_id="bobs")
    rig.say("a question")
    rig.say("a question", session_id=SECOND)
    await done(rig.ask())
    await done(rig.ask(username="bob"))
    await rig.service.forget_account(OWNER)
    assert set(await rig.stored()) == {SECOND}
    assert (await done(rig.ask(username="bob")))["status"] == "current"
    assert len(rig.model.session_calls) == 2


async def test_a_session_that_is_another_accounts_now_is_not_in_the_first_ones_overview(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    for session_id in (SESSION, SECOND):
        rig.open(session_id)
        rig.say("a question", session_id=session_id)
    await done(rig.ask())
    await rig.advance(40)
    rig.open(THIRD)
    rig.say("a question", session_id=THIRD)
    # The next overview waits for its minute. Before it is over the session is bob's.
    call = rig.asking()
    await settle()
    rig.remove(SESSION)
    let_bob_in(rig)
    rig.open(SESSION, username="bob", device_id="bobs", title="Private")
    rig.say("a question")
    await done(rig.ask(username="bob"))
    await rig.advance(20)
    result = await done(call)
    assert result["untrusted"]["overview"]["text"] == "overview 2"
    assert "Private" not in rig.model.overview_calls[1]
    assert [row["id"] for row in result["sessions"]] == [THIRD, SECOND]


# ---- one session id, somebody else's now, and nobody said that it left ----


def hand_over(rig: Rig, device_id: str, username: str) -> None:
    """The index has the session under another computer, and the hub has told nobody yet."""
    rig.sessions.rows.pop(SESSION)
    rig.host.history[SESSION] = []
    rig.open(SESSION, username=username, device_id=device_id)
    rig.say("words of the other one", "an answer")


@pytest.mark.parametrize("theirs", ["bobs", OTHER_DEVICE])
async def test_a_session_under_another_account_or_computer_is_begun_anew(
    tmp_path: Path, theirs: str
) -> None:
    rig = await make_rig(tmp_path)
    let_bob_in(rig)
    rig.computers.add(OTHER_DEVICE, OWNER, "linux-box")
    for session_id in (SESSION, SECOND):
        rig.open(session_id)
        rig.say("a question", "an answer", session_id=session_id)
    first = await done(rig.ask())
    username = "bob" if theirs == "bobs" else OWNER
    hand_over(rig, theirs, username)

    rig.model.session_gate = asyncio.Event()
    soon = await done(rig.ask(username=username, computer_id=theirs, timeout_seconds=0))
    row = row_of(soon)
    assert (row["summary_status"], row["read_percent"]) == ("updating", 0)
    assert row["untrusted"]["summary"] is None
    assert row_of(first)["untrusted"]["summary"] not in json.dumps(soon)
    # What the first one had is gone, from the disk and out of every overview.
    assert set(await rig.stored()) == {SECOND}
    assert not any(SESSION in kept.session_ids for kept in overviews(rig))

    rig.model.session_gate.set()
    result = await done(rig.ask(username=username, computer_id=theirs))
    assert row_of(result)["untrusted"]["summary"] == "summary 3"
    assert rig.model.session_calls[2].known is None
    assert "words of the other one" in rig.model.session_calls[2].conversation
    kept = (await rig.stored())[SESSION]
    assert (kept.username, kept.device_id) == (username, theirs)


async def test_work_under_way_for_the_one_it_was_leaves_nothing_behind(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    let_bob_in(rig)
    rig.open()
    rig.say("a question", "an answer")
    gate = rig.model.session_gate = asyncio.Event()
    waiting = rig.asking()
    await until(lambda: len(rig.model.session_calls) == 1)
    hand_over(rig, "bobs", "bob")
    rig.model.session_gate = None
    theirs = await done(rig.ask(username="bob"))
    gate.set()
    assert row_of(theirs)["untrusted"]["summary"] == "summary 2"
    assert (await rig.stored())[SESSION].username == "bob"
    with pytest.raises(ToolFailure, match="No session works in that folder"):
        await done(waiting)


async def test_a_call_is_not_told_the_summary_of_whoever_has_the_session_now(
    tmp_path: Path,
) -> None:
    """Whatever the index says: the call still has the session as its own computer's."""
    rig = await make_rig(tmp_path)
    let_bob_in(rig)
    rig.open()
    rig.say("a question", "an answer")
    found = dict(rig.sessions.rows[SESSION].summary)
    assert found["device_id"] == DEVICE
    hand_over(rig, "bobs", "bob")
    await done(rig.ask(username="bob"))
    assert rig.service.standing(found) is None
    assert rig.service.standing(rig.sessions.rows[SESSION].summary) is not None
