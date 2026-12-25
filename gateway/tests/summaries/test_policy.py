"""A74: the deployment's policy says who may have summaries, and a refusal answers for a minute."""

from __future__ import annotations

import asyncio
import gc
import logging
from pathlib import Path
from typing import Any

import pytest

from rc_gateway.board.llm import ModelFailure
from rc_gateway.board.policy import (
    BILLING_NOT_CONFIGURED,
    QUOTA_EXCEEDED,
    SUBSCRIPTION_REQUIRED,
    UNSUPPORTED,
    BoardRefusal,
)
from rc_gateway.mcp.tools.errors import ToolFailure
from rc_gateway.summaries import calls
from rc_gateway.summaries.limits import REFRESHES_PER_ACCOUNT

from .fakes import (
    FOLDER,
    OWNER,
    PATIENCE,
    SECOND,
    SESSION,
    Rig,
    done,
    make_rig,
    outcomes,
    row_of,
    settle,
    summary_answer,
    talking_rig,
    tell_three_parts,
    text_of,
    until,
)

UNAVAILABLE = "This gateway cannot make project summaries right now."
SENTENCES = {
    SUBSCRIPTION_REQUIRED: "This account's plan does not include project summaries. Every other "
    "tool works.",
    BILLING_NOT_CONFIGURED: UNAVAILABLE,
    UNSUPPORTED: UNAVAILABLE,
}


async def refusal(rig: Rig, folder: str = FOLDER) -> str:
    """The sentence a call is refused with."""
    with pytest.raises(ToolFailure) as refused:
        await done(rig.ask(folder))
    return str(refused.value)


def over(*parts: str) -> list[Any]:
    """A script that answers for ``parts`` and is then refused over the account's allowance."""
    return [*map(summary_answer, parts), BoardRefusal(QUOTA_EXCEEDED)]


async def asked(rig: Rig) -> asyncio.Task[Any]:
    """A call that waits while the policy is asked whether its work may begin."""
    rig.policy.gate = asyncio.Event()
    call = rig.asking()
    await until(lambda: rig.policy.admits != [])
    return call


# ---- at the start of a call ----


@pytest.mark.parametrize("reason", SENTENCES)
async def test_an_account_without_summaries_is_told_so_before_anything_is_looked_up(
    tmp_path: Path, reason: str
) -> None:
    rig = await talking_rig(tmp_path, FOLDER)
    rig.policy.reason = reason
    listed: list[bool] = []
    rig.sessions.before_list = lambda: listed.append(True)
    assert await refusal(rig) == SENTENCES[reason]
    assert await refusal(rig, "") == SENTENCES[reason]
    assert (listed, rig.host.asks, rig.policy.admits, rig.model.session_calls) == ([], [], [], [])


async def test_a_call_is_judged_once_at_its_start(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER)
    call = await asked(rig)
    rig.policy.reason = SUBSCRIPTION_REQUIRED
    assert rig.policy.gate is not None
    rig.policy.gate.set()
    assert row_of(await done(call))["untrusted"]["summary"] == "summary 1"
    assert rig.policy.quicks == [OWNER]


# ---- before any work ----


async def test_a_piece_of_work_asks_once_however_many_parts_it_reads(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    tell_three_parts(rig)
    assert (await done(rig.ask()))["status"] == "current"
    assert (rig.policy.admits, len(rig.model.session_calls)) == ([OWNER], 3)


async def test_a_call_that_finds_nothing_new_asks_nobody(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER)
    first = await done(rig.ask())
    rig.policy.admits.clear()
    await rig.advance(3600)
    assert await done(rig.ask()) == first
    assert rig.policy.admits == []


async def test_one_question_answers_everybody_who_waits_for_it(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER, FOLDER)
    call = await asked(rig)
    another = rig.asking()
    await settle()
    # Nothing is read before the answer.
    assert (rig.policy.admits, rig.host.asks) == ([OWNER], [])
    assert rig.policy.gate is not None
    rig.policy.gate.set()
    for result in (await done(call), await done(another)):
        assert {row["summary_status"] for row in result["sessions"]} == {"current"}
    # Once for the three sessions, and once for the overview.
    assert (rig.policy.admits, rig.policy.most_active) == ([OWNER, OWNER], 1)


async def test_a_session_that_leaves_does_not_cut_the_question_short(tmp_path: Path) -> None:
    """The question may be making the account's token, which half made is of no use to anybody."""
    lost: list[dict[str, Any]] = []
    asyncio.get_running_loop().set_exception_handler(lambda _, context: lost.append(context))
    rig = await talking_rig(tmp_path, FOLDER)
    call = await asked(rig)
    rig.remove()
    with pytest.raises(ToolFailure, match="No session works in that folder"):
        await done(call)
    assert (rig.policy.active, rig.policy.given_up) == (1, 0)
    rig.policy.refusals = [ModelFailure("the billing side fell over")]
    assert rig.policy.gate is not None
    rig.policy.gate.set()
    await until(lambda: rig.policy.active == 0)
    await settle()
    gc.collect()
    # Nobody waited for the answer any more, which is no error of its own.
    assert (lost, rig.host.asks) == ([], [])


# ---- the allowance is used up ----


async def test_without_allowance_a_call_gets_the_summaries_there_are(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER)
    first = await done(rig.ask())
    await rig.advance(61)
    rig.say("something new", "and an answer")
    rig.host.asks.clear()
    rig.policy.refusals = [BoardRefusal(QUOTA_EXCEEDED)]
    result = await done(rig.ask())
    row = row_of(result)
    assert (row["summary_status"], row["reason"]) == ("behind", "quota_exceeded")
    assert (row["retry_after_seconds"], row["read_percent"]) == (None, 50)
    assert row["untrusted"] == row_of(first)["untrusted"]
    assert row_of(result, SECOND)["summary_status"] == "current"
    assert (result["status"], text_of(result)) == ("behind", "overview 1")
    assert (rig.host.asks, len(rig.model.session_calls)) == ([], 2)


async def test_it_is_no_failure_and_is_tried_again_after_a_minute(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER)
    rig.policy.refusals = [BoardRefusal(QUOTA_EXCEEDED)]
    assert row_of(await done(rig.ask()))["reason"] == "quota_exceeded"
    assert SESSION not in await rig.stored()
    await rig.advance(59)
    assert row_of(await done(rig.ask()))["reason"] == "quota_exceeded"
    assert (rig.policy.admits, rig.host.asks) == ([OWNER], [])
    await rig.advance(1)
    assert (await done(rig.ask()))["status"] == "current"
    assert rig.policy.admits == [OWNER, OWNER]


async def test_it_answers_for_a_session_that_waited_for_its_turn_meanwhile(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    for number in range(REFRESHES_PER_ACCOUNT + 1):
        rig.open(f"session-{number}")
        rig.say("a question", session_id=f"session-{number}")
    rig.policy.refusals = [BoardRefusal(QUOTA_EXCEEDED)]
    result = await done(rig.ask())
    assert {row["reason"] for row in result["sessions"]} == {"quota_exceeded"}
    assert (rig.policy.admits, rig.host.asks) == ([OWNER], [])


async def test_what_was_read_before_it_ran_out_is_kept_and_gone_on_with(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    tell_three_parts(rig)
    rig.model.session_script = over("the first part")
    row = row_of(await done(rig.ask()))
    stored = (await rig.stored())[SESSION]
    assert (stored.failures, stored.retry_at, stored.checked_seq) == (0, None, 0)
    assert 0 < stored.through_seq < 60
    assert (row["summary_status"], row["reason"]) == ("behind", "quota_exceeded")
    assert (row["retry_after_seconds"], row["read_percent"]) == (
        None,
        stored.through_seq * 100 // 60,
    )
    assert row["untrusted"]["summary"] == "the first part"
    rig.host.asks.clear()
    # The model's refusal holds for as long as the policy's, and nobody is asked meanwhile.
    await rig.advance(59)
    assert row_of(await done(rig.ask()))["reason"] == "quota_exceeded"
    assert (rig.host.asks, rig.policy.admits) == ([], [OWNER])
    await rig.advance(1)
    result = await done(rig.ask())
    assert rig.host.cursors() == [stored.through_seq]
    assert rig.model.session_calls[2].known["text"] == "the first part"
    assert (result["status"], len(rig.model.session_calls)) == ("current", 4)


async def test_the_accounts_other_work_stops_calling_as_well(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    for session_id in (SESSION, SECOND):
        tell_three_parts(rig, session_id)
    rig.model.session_gate = asyncio.Event()
    rig.model.session_script = over()
    call = rig.asking()
    await until(lambda: len(rig.model.session_calls) == 2)
    rig.model.session_gate.set()
    result = await done(call)
    # One call was refused, the other one answered, and its session asks for no second part.
    assert {row["reason"] for row in result["sessions"]} == {"quota_exceeded"}
    assert sorted(row["read_percent"] > 0 for row in result["sessions"]) == [False, True]
    assert len(rig.model.session_calls) == 2
    assert [row.failures for row in (await rig.stored()).values()] == [0]


@pytest.mark.parametrize("by", ["the policy", "the model"])
async def test_an_overview_that_is_refused_leaves_the_one_there_is(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, by: str
) -> None:
    caplog.set_level(logging.INFO)
    rig = await talking_rig(tmp_path, FOLDER, FOLDER)
    await done(rig.ask())
    await rig.advance(61)
    rig.say("something new")
    if by == "the policy":
        # The session is read, and then its summary cannot go into a new overview any more.
        rig.policy.refusals = [None, *over(), *over()]
    else:
        rig.model.overview_script = [*over(), *over()]
    # However often it is refused, it is tried again a minute later.
    for asked_at in (0, 30, 60, 90):
        result = await done(rig.ask())
        assert (result["overview_status"], result["overview_reason"]) == (
            "behind",
            "quota_exceeded",
        ), asked_at
        assert result["overview_retry_after_seconds"] is None
        assert text_of(result) == "overview 1"
        assert {row["summary_status"] for row in result["sessions"]} == {"current"}
        await rig.advance(30)
    tried = len(rig.model.overview_calls)
    result = await done(rig.ask())
    assert (result["status"], text_of(result)) == ("current", f"overview {tried + 1}")
    assert outcomes(caplog, "project overview") == [
        "written",
        "quota_exceeded",
        "quota_exceeded",
        "written",
    ]


async def test_the_log_says_that_the_allowance_was_used_up(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    rig = await make_rig(tmp_path)
    tell_three_parts(rig)
    rig.model.session_script = over("the first part")
    await done(rig.ask())
    rig.policy.refusals = [BoardRefusal(QUOTA_EXCEEDED)]
    await rig.advance(60)
    await done(rig.ask())
    assert outcomes(caplog, "session summary") == ["quota_exceeded", "quota_exceeded"]


async def test_one_accounts_refusal_is_nobody_elses(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER)
    rig.computers.add("bobs", "bob", "bobs-mac")
    rig.host.online.add("bobs")
    rig.open(SECOND, username="bob", device_id="bobs")
    rig.say("a question", session_id=SECOND)
    rig.policy.refusals = [BoardRefusal(QUOTA_EXCEEDED)]
    assert row_of(await done(rig.ask()))["reason"] == "quota_exceeded"
    assert (await done(rig.ask(username="bob")))["status"] == "current"


async def test_an_account_made_anew_has_nothing_against_it(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER)
    rig.policy.refusals = [BoardRefusal(QUOTA_EXCEEDED)]
    await done(rig.ask())
    await rig.service.forget_account(OWNER)
    assert (await done(rig.ask()))["status"] == "current"


async def test_the_question_about_a_deleted_account_answers_for_nobody_else(
    tmp_path: Path,
) -> None:
    """Another account may have its name before it is answered."""
    rig = await talking_rig(tmp_path, FOLDER)
    rig.policy.refusals = [BoardRefusal(QUOTA_EXCEEDED)]
    before = await asked(rig)
    old_question = rig.policy.gate
    await rig.service.forget_account(OWNER)
    await done(before)
    rig.policy.gate = asyncio.Event()
    now = rig.asking()
    await until(lambda: len(rig.policy.admits) == 2)
    assert old_question is not None
    old_question.set()
    await until(lambda: rig.policy.active == 1)
    rig.policy.gate.set()
    assert (await done(now))["status"] == "current"


# ---- everything else the policy can say of a piece of work ----


@pytest.mark.parametrize("reason", SENTENCES)
async def test_what_only_the_billing_side_knew_is_told_in_the_same_words(
    tmp_path: Path, reason: str
) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER)
    rig.policy.refusals = [BoardRefusal(reason)]
    assert await refusal(rig) == SENTENCES[reason]
    assert await refusal(rig) == SENTENCES[reason]
    assert (rig.policy.admits, rig.host.asks) == ([OWNER], [])
    await rig.advance(60)
    await done(rig.ask())
    # Of an overview alone as well.
    await rig.advance(60)
    rig.say("something new")
    rig.policy.refusals = [None, BoardRefusal(reason)]
    assert await refusal(rig) == SENTENCES[reason]
    assert len(rig.model.session_calls) == 3


async def test_a_billing_side_that_cannot_be_asked_is_a_failure(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER, FOLDER, FOLDER)
    down = ModelFailure("billing_provider_unavailable")
    rig.policy.refusals = [down]
    result = await done(rig.ask())
    told = {(row["reason"], row["retry_after_seconds"]) for row in result["sessions"]}
    assert (told, rig.host.asks) == ({("model_failed", 60)}, [])
    assert [row.failures for row in (await rig.stored()).values()] == [1, 1, 1]
    await rig.advance(60)
    assert (await done(rig.ask()))["status"] == "current"
    await rig.advance(60)
    rig.say("something new")
    rig.policy.refusals = [None, down]
    result = await done(rig.ask())
    assert (result["overview_reason"], result["overview_retry_after_seconds"]) == (
        "model_failed",
        60,
    )


# ---- a gateway that stops ----


async def test_a_question_under_way_is_answered_before_the_gateway_stops(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, FOLDER)
    await asked(rig)
    stopping = asyncio.create_task(rig.service.stop())
    await settle()
    assert not rig.model.closed
    assert rig.policy.gate is not None
    rig.policy.gate.set()
    await asyncio.wait_for(stopping, PATIENCE)
    assert (rig.policy.given_up, rig.model.closed, rig.host.asks) == (0, True, [])


async def test_a_question_without_an_answer_does_not_keep_it_from_stopping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(calls, "CLOSING_SECONDS", 0.01)
    rig = await talking_rig(tmp_path, FOLDER)
    await asked(rig)
    await asyncio.wait_for(rig.service.stop(), PATIENCE)
    assert (rig.policy.given_up, rig.model.closed) == (1, True)
