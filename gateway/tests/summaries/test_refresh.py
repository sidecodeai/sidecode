"""A74: what one session's summary is made from: the whole conversation once, then what is new."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from rc_gateway.board.llm import ModelFailure
from rc_gateway.summaries.limits import BACKOFF_SECONDS, CHUNK_CHARS

from ..board.fakes import OWN_COMMANDS, OwnCommand, person, reply
from .fakes import (
    DEVICE,
    OTHER_DEVICE,
    OWNER,
    SECOND,
    SESSION,
    THIRD,
    FakeModel,
    Rig,
    done,
    make_rig,
    row_of,
    summary_answer,
    until,
)

MARK = re.compile(r"m-\d+")


def marks(model: FakeModel, start: int = 0) -> list[str]:
    """The marks of every event the model was sent, in the order it was sent them."""
    return [
        mark for call in model.session_calls[start:] for mark in MARK.findall(call.conversation)
    ]


def tell_at_length(rig: Rig, count: int, *, session_id: str = SESSION) -> None:
    """Long messages, each with a mark of its own: about 26 of them fill one call."""
    first = rig.sessions.rows[session_id].last_seq + 1
    messages = [person(seq, f"m-{seq} " + "x" * 4000) for seq in range(first, first + count)]
    rig.add(*messages, session_id=session_id)


# ---- the first time, and then only what is new ----


async def test_the_first_summary_reads_the_whole_history_from_its_start(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    tell_at_length(rig, 450)
    result = await done(rig.ask())

    assert marks(rig.model) == [f"m-{seq}" for seq in range(1, 451)]
    assert rig.host.cursors() == [0, 200, 400]
    assert all(ask["brief"] is True and ask["limit"] == 200 for ask in rig.host.asks)
    calls = rig.model.session_calls
    assert len(calls) > 450 * 3000 / CHUNK_CHARS
    assert all(len(call.conversation) <= CHUNK_CHARS for call in calls)
    # Each call is given the summary the last one made.
    assert calls[0].known is None
    assert [call.known["text"] for call in calls[1:]] == [
        f"summary {number}" for number in range(1, len(calls))
    ]
    row = row_of(result)
    assert row["untrusted"]["summary"] == f"summary {len(calls)}"
    assert (row["summary_status"], row["read_percent"]) == ("current", 100)
    assert (row["reason"], row["retry_after_seconds"]) == (None, None)
    assert result["status"] == "current"


async def test_nothing_new_asks_neither_the_computer_nor_the_model(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    first = await done(rig.ask())
    asks, calls = len(rig.host.asks), len(rig.model.session_calls)
    await rig.advance(3600)
    again = await done(rig.ask())
    assert (len(rig.host.asks), len(rig.model.session_calls)) == (asks, calls)
    assert rig.model.overview_calls == []
    assert again == first


async def test_new_messages_are_read_from_the_cursor_into_the_summary_there_is(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2", "m-3", "m-4")
    rig.model.session_script = [
        summary_answer(
            "The login fails.",
            progress=["Read the log"],
            attention=[{"kind": "failing", "text": "test_login"}],
        ),
        summary_answer("The login works."),
    ]
    await done(rig.ask())
    await rig.advance(61)
    rig.say("m-5", "m-6")
    rig.host.asks.clear()
    result = await done(rig.ask())

    assert rig.host.cursors() == [4]
    assert marks(rig.model, 1) == ["m-5", "m-6"]
    assert rig.model.session_calls[1].known == {
        "text": "The login fails.",
        "progress": ["Read the log"],
        "conclusions": [],
        "attention": [{"kind": "failing", "text": "test_login"}],
    }
    # What is over left the summary with the new one.
    row = row_of(result)
    assert row["untrusted"]["summary"] == "The login works."
    assert row["untrusted"]["attention"] == []


async def test_events_that_are_never_stored_are_looked_for_once_and_cost_no_call(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    await done(rig.ask())
    await rig.advance(61)
    # A `status` and a `meta` event count in `last_seq` and are in no history.
    rig.change(last_seq=4)
    result = await done(rig.ask())
    assert row_of(result)["summary_status"] == "current"
    await rig.advance(61)
    await done(rig.ask())
    assert rig.host.cursors() == [0, 2]
    assert len(rig.model.session_calls) == 1
    assert (await rig.stored())[SESSION].checked_seq == 4


@pytest.mark.parametrize("command", OWN_COMMANDS)
async def test_a_command_the_device_answered_is_read_over_and_costs_no_call(
    tmp_path: Path, command: OwnCommand
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    before = row_of(await done(rig.ask()))
    await rig.advance(61)
    asked = command(3)
    rig.add(*asked)
    row = row_of(await done(rig.ask()))
    assert row["summary_status"] == "current"
    assert row["untrusted"]["summary"] == before["untrusted"]["summary"]
    assert len(rig.model.session_calls) == 1
    assert (await rig.stored())[SESSION].through_seq == asked[-1]["seq"]


@pytest.mark.parametrize("command", OWN_COMMANDS)
async def test_a_command_during_a_turn_does_not_reach_the_model(
    tmp_path: Path, command: OwnCommand
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.add(person(1, "m-1"), *command(2), reply(5, "m-5"))
    await done(rig.ask())
    [call] = rig.model.session_calls
    assert call.conversation == "--- round 1 ---\nUSER: m-1\nAGENT: m-5"


async def test_a_session_that_said_nothing_yet_is_current_without_a_summary(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    result = await done(rig.ask())
    row = row_of(result)
    assert (row["summary_status"], row["read_percent"]) == ("current", 100)
    assert (row["untrusted"]["summary"], row["summary_made_at"]) == (None, None)
    assert (result["status"], result["untrusted"]["overview"]) == ("current", None)
    assert rig.host.asks == []


async def test_what_arrives_while_the_history_is_read_is_read_the_next_time(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")

    def talk() -> None:
        rig.model.on_session = None
        rig.say("m-3")

    rig.model.on_session = talk
    result = await done(rig.ask())
    # Everything it had said when the call looked is in the summary.
    assert row_of(result)["summary_status"] == "current"
    await rig.advance(61)
    await done(rig.ask())
    assert marks(rig.model) == ["m-1", "m-2", "m-3"]


async def test_what_is_said_right_after_the_last_page_was_made_is_read_the_next_time(
    tmp_path: Path,
) -> None:
    """The page says that there is no more, and the gateway hears of more before it has the page."""
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")

    def talk(request: object) -> None:
        rig.host.on_answer = None
        rig.say("m-3")

    rig.host.on_answer = talk
    await done(rig.ask())
    await rig.advance(61)
    assert row_of(await done(rig.ask()))["summary_status"] == "current"
    assert marks(rig.model) == ["m-1", "m-2", "m-3"]


async def test_a_history_ahead_of_what_the_gateway_heard_is_not_read_twice(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    # The computer has stored a third message whose event has not arrived yet.
    rig.host.history[SESSION].append(person(3, "m-3"))
    await done(rig.ask())
    await rig.advance(61)
    await done(rig.ask())
    assert marks(rig.model) == ["m-1", "m-2", "m-3"]
    assert rig.host.cursors() == [0]


# ---- half-way, and what fails ----


async def test_a_refresh_that_stopped_half_way_goes_on_from_there(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    tell_at_length(rig, 100)
    rig.model.session_script = [
        summary_answer("one"),
        summary_answer("two"),
        ModelFailure("the summary model is unreachable"),
    ]
    row = row_of(await done(rig.ask()))
    assert (row["summary_status"], row["reason"]) == ("behind", "model_failed")
    assert row["retry_after_seconds"] == BACKOFF_SECONDS[0]
    assert row["untrusted"]["summary"] == "two"
    assert 0 < row["read_percent"] < 100
    read = marks(rig.model)
    kept = (await rig.stored())[SESSION]
    assert (kept.failures, kept.checked_seq) == (1, 0)

    await rig.advance(BACKOFF_SECONDS[0])
    result = await done(rig.ask())
    assert row_of(result)["summary_status"] == "current"
    # The part that failed is sent again, and nothing before it.
    failed = marks(rig.model)[len(read) :]
    assert failed == [f"m-{seq}" for seq in range(kept.through_seq + 1, 101)]
    assert rig.model.session_calls[3].known["text"] == "two"
    assert (await rig.stored())[SESSION].failures == 0


async def test_failures_in_a_row_wait_longer_and_a_success_forgets_them(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    for seconds in (*BACKOFF_SECONDS, BACKOFF_SECONDS[-1]):
        rig.model.session_script = [ModelFailure("no")]
        assert row_of(await done(rig.ask()))["retry_after_seconds"] == seconds
        await rig.advance(seconds - 1)
        calls = len(rig.model.session_calls)
        row = row_of(await done(rig.ask()))
        assert (row["reason"], row["retry_after_seconds"]) == ("model_failed", 1)
        assert len(rig.model.session_calls) == calls
        await rig.advance(1)
    assert row_of(await done(rig.ask()))["summary_status"] == "current"
    await rig.advance(61)
    rig.say("m-3")
    rig.model.session_script = [ModelFailure("no")]
    assert row_of(await done(rig.ask()))["retry_after_seconds"] == BACKOFF_SECONDS[0]


@pytest.mark.parametrize("answer", ["I would rather not.", "[]", '{"progress": ["x"]}'])
async def test_an_answer_that_is_no_summary_is_a_failure(tmp_path: Path, answer: str) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    rig.model.session_script = [answer]
    row = row_of(await done(rig.ask()))
    assert (row["summary_status"], row["reason"]) == ("behind", "model_failed")
    assert (row["untrusted"]["summary"], row["read_percent"]) == (None, 0)


@pytest.mark.parametrize("failing", ["error", "silent"])
async def test_a_history_that_cannot_be_read_backs_off_and_says_so(
    tmp_path: Path, failing: str
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    rig.host.failing = failing
    row = row_of(await done(rig.ask()))
    assert (row["summary_status"], row["reason"]) == ("behind", "history_unavailable")
    assert row["retry_after_seconds"] == BACKOFF_SECONDS[0]
    assert rig.model.session_calls == []
    rig.host.failing = None
    await rig.advance(BACKOFF_SECONDS[0])
    assert row_of(await done(rig.ask()))["summary_status"] == "current"


async def test_a_page_that_is_too_large_is_asked_for_again_in_smaller_ones(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say(*(f"m-{number}" for number in range(1, 121)))
    rig.host.failing = "large"
    result = await done(rig.ask())
    assert row_of(result)["summary_status"] == "current"
    assert marks(rig.model) == [f"m-{seq}" for seq in range(1, 121)]
    assert [ask["limit"] for ask in rig.host.asks] == [200, 50, 200, 50, 200, 50]


async def test_an_offline_computer_costs_no_back_off(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    await done(rig.ask())
    await rig.advance(61)
    rig.say("m-3")
    rig.host.online.discard(DEVICE)
    result = await done(rig.ask())
    row = row_of(result)
    assert (row["summary_status"], row["reason"]) == ("behind", "computer_offline")
    assert row["retry_after_seconds"] is None
    # The summary there is, and how much of the conversation it holds.
    assert (row["untrusted"]["summary"], row["read_percent"]) == ("summary 1", 66)
    assert result["project"]["computers"] == [{"id": DEVICE, "name": "mac-studio", "online": False}]
    rig.host.online.add(DEVICE)
    assert row_of(await done(rig.ask()))["summary_status"] == "current"


async def test_a_computer_that_goes_away_during_the_read_costs_none_either(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    rig.host.on_read = lambda _: rig.host.online.discard(DEVICE)
    row = row_of(await done(rig.ask()))
    assert row["reason"] == "computer_offline"
    assert (await rig.stored()) == {}
    rig.host.on_read = None
    rig.host.online.add(DEVICE)
    assert row_of(await done(rig.ask()))["summary_status"] == "current"


async def test_an_unexpected_error_is_a_failure_too(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("m-1", "m-2")
    rig.model.session_script = [ValueError("a bug")]
    row = row_of(await done(rig.ask()))
    assert (row["reason"], row["retry_after_seconds"]) == ("model_failed", BACKOFF_SECONDS[0])


# ---- one computer, one read at a time ----


async def test_a_computer_reads_one_page_at_a_time(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    for session_id in (SESSION, SECOND, THIRD):
        rig.open(session_id)
        rig.say("m-1", "m-2", session_id=session_id)
    result = await done(rig.ask())
    assert [row["summary_status"] for row in result["sessions"]] == ["current"] * 3
    assert rig.host.most_reading == 1


async def test_two_computers_are_read_side_by_side(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.computers.add(OTHER_DEVICE, OWNER, "linux-box")
    rig.open()
    rig.open(SECOND, device_id=OTHER_DEVICE)
    rig.say("m-1")
    rig.say("m-1", session_id=SECOND)
    rig.host.gate = asyncio.Event()
    call = rig.asking()
    await until(lambda: rig.host.reading == {DEVICE: 1, OTHER_DEVICE: 1})
    rig.host.gate.set()
    assert (await done(call))["status"] == "current"
