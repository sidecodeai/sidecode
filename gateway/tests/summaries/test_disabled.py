"""A74: disabling an account ends the work under way for it at once and takes nothing away.

Its sessions are still its own, unlike a deleted account's (``test_endings.py``). So what was read
of them is kept, and once the account is enabled again a call goes on from there.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest

from rc_gateway.summaries.limits import PROJECT_INTERVAL_SECONDS, REFRESHES_PER_ACCOUNT

from .fakes import (
    FOLDER,
    OWNER,
    SECOND,
    SESSION,
    THIRD,
    done,
    make_rig,
    outcomes,
    row_of,
    settle,
    talking_rig,
    tell_three_parts,
    text_of,
    until,
)


async def test_a_session_being_read_is_gone_on_with_from_where_it_stopped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    rig = await make_rig(tmp_path)
    tell_three_parts(rig)
    second_part = rig.model.holding["word 40 "] = asyncio.Event()
    call = rig.asking()
    await until(lambda: len(rig.model.session_calls) == 2)
    rig.service.end_account(OWNER)
    # The call that waited is answered, and starts nothing of it again.
    result = await done(call)
    second_part.set()
    await settle()
    assert (len(rig.model.session_calls), rig.model.active) == (2, 0)
    assert outcomes(caplog, "session summary") == ["stopped"]
    row = row_of(result)
    assert (row["summary_status"], row["untrusted"]["summary"]) == ("updating", "summary 1")
    stored = (await rig.stored())[SESSION]
    assert (stored.through_seq, stored.failures, stored.retry_at) == (26, 0, None)
    # Without any more time passing, as the first refresh had not read to the end.
    result = await done(rig.ask())
    assert rig.host.cursors() == [0, stored.through_seq]
    assert rig.model.session_calls[2].known["text"] == "summary 1"
    assert (result["status"], len(rig.model.session_calls)) == ("current", 4)


async def test_a_session_that_waits_for_its_turn_is_not_read_any_more(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    for number in range(REFRESHES_PER_ACCOUNT + 1):
        rig.open(f"session-{number}")
        rig.say("a question", session_id=f"session-{number}")
    rig.model.session_gate = asyncio.Event()
    call = rig.asking()
    await until(lambda: len(rig.host.asks) == REFRESHES_PER_ACCOUNT)
    rig.service.end_account(OWNER)
    rig.model.session_gate.set()
    await done(call)
    await settle()
    assert (len(rig.host.asks), await rig.stored()) == (REFRESHES_PER_ACCOUNT, {})


async def test_an_overview_being_written_ends_and_the_one_there_is_stays(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER)
    await done(rig.ask())
    await rig.advance(PROJECT_INTERVAL_SECONDS)
    rig.change(title="Another name")
    rig.model.overview_gate = asyncio.Event()
    call = rig.asking()
    await until(lambda: len(rig.model.overview_calls) == 2)
    rig.service.end_account(OWNER)
    assert text_of(await done(call)) == "overview 1"
    rig.model.overview_gate.set()
    await settle()
    assert (len(rig.model.overview_calls), rig.model.active) == (2, 0)
    await rig.advance(PROJECT_INTERVAL_SECONDS)
    assert text_of(await done(rig.ask())) == "overview 3"


async def test_another_accounts_work_goes_on(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER)
    rig.computers.add("bobs", "bob", "bobs-mac")
    rig.host.online.add("bobs")
    rig.open(SECOND, username="bob", device_id="bobs")
    rig.say("a question", session_id=SECOND)
    rig.model.session_gate = asyncio.Event()
    rig.asking()
    bobs = rig.asking(username="bob")
    await until(lambda: len(rig.model.session_calls) == 2)
    rig.service.end_account(OWNER)
    await settle()
    assert not bobs.done()
    rig.model.session_gate.set()
    assert (await done(bobs))["status"] == "current"
    await settle()
    assert (len(rig.model.session_calls), set(await rig.stored())) == (2, {SECOND})


async def test_another_accounts_overview_is_written_to_the_end(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER)
    rig.computers.add("bobs", "bob", "bobs-mac")
    rig.host.online.add("bobs")
    for session_id in (THIRD, "another-of-bobs"):
        rig.open(session_id, username="bob", device_id="bobs")
        rig.say("a question", session_id=session_id)
    rig.model.overview_gate = asyncio.Event()
    mine, bobs = rig.asking(), rig.asking(username="bob")
    await until(lambda: len(rig.model.overview_calls) == 2)
    rig.service.end_account(OWNER)
    assert text_of(await done(mine)) is None
    rig.model.overview_gate.set()
    result = await done(bobs)
    assert (result["status"], text_of(result) is None) == ("current", False)
    assert (len(rig.model.overview_calls), rig.model.active) == (2, 0)
