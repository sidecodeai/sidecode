"""A74: many calls are one piece of work, and every limit leaves a call with what there is."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

import pytest

from rc_gateway.summaries import calls as model_calls
from rc_gateway.summaries.folders import Project, folder_of
from rc_gateway.summaries.limits import (
    BACKOFF_SECONDS,
    CALLS_KEPT_FOR_OVERVIEWS,
    CONCURRENT_CALLS,
    LAST_CHUNK_SECONDS,
    OVERVIEW_SECONDS,
    SESSION_INTERVAL_SECONDS,
    SESSIONS_PER_PROJECT,
)

from ..board.fakes import person
from .fakes import (
    DEVICE,
    OWNER,
    SECOND,
    SESSION,
    THIRD,
    done,
    make_rig,
    row_of,
    settle,
    summary_answer,
    talking_rig,
    text_of,
    until,
)

# ---- one piece of work, however many ask ----


async def test_many_callers_share_one_refresh_per_session_and_one_overview_per_project(
    tmp_path: Path,
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api", "/work/docs")
    calls = [rig.asking(folder) for folder in ("/work/shop", "/work", "/work/shop/") for _ in "123"]
    results = [await done(call) for call in calls]
    assert len(rig.model.session_calls) == 3
    assert len(rig.host.asks) == 3
    assert len(rig.model.overview_calls) == 2
    assert {result["status"] for result in results} == {"current"}
    shop, work, spelled_otherwise = results[0], results[3], results[6]
    assert [row["id"] for row in shop["sessions"]] == [SECOND, SESSION]
    assert [row["id"] for row in work["sessions"]] == [THIRD, SECOND, SESSION]
    assert spelled_otherwise["untrusted"] == shop["untrusted"]


async def test_a_caller_that_goes_away_takes_nothing_with_it(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.model.session_gate = asyncio.Event()
    leaving, staying = rig.asking("/work/shop"), rig.asking("/work/shop")
    await until(lambda: len(rig.model.session_calls) == 2)
    leaving.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await leaving
    rig.model.session_gate.set()
    assert (await done(staying))["status"] == "current"
    assert len(rig.model.session_calls) == 2


async def test_the_work_goes_on_when_nobody_waits_for_it_any_more(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.model.session_gate = asyncio.Event()
    call = rig.asking("/work/shop")
    await until(lambda: len(rig.model.session_calls) == 2)
    call.cancel()
    rig.model.session_gate.set()
    await until(lambda: len(rig.model.overview_calls) == 1)
    await settle()
    result = await done(rig.ask("/work/shop"))
    assert (result["status"], text_of(result)) == ("current", "overview 1")
    assert len(rig.model.session_calls) == 2


async def test_an_overview_without_a_session_that_was_read_meanwhile_is_behind(
    tmp_path: Path,
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.model.overview_gate = asyncio.Event()
    first = rig.asking("/work/shop")
    await until(lambda: len(rig.model.overview_calls) == 1)
    # A third session appears, is asked for and is read while that overview is being written.
    rig.open(THIRD, cwd="/work/shop/web")
    rig.say("a question", "an answer", session_id=THIRD)
    second = rig.asking("/work/shop")
    await until(lambda: len(rig.model.session_calls) == 3)
    await settle()
    rig.model.overview_gate.set()
    assert (await done(first))["overview_status"] == "current"
    result = await done(second)
    assert [row["summary_status"] for row in result["sessions"]] == ["current"] * 3
    assert (result["overview_status"], text_of(result)) == ("behind", "overview 1")


async def test_the_work_is_for_every_session_its_calls_found(tmp_path: Path) -> None:
    """A call that joins again brings what it found at first, which may be less than another did."""
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api", "/work/shop/web")
    rig.model.session_gate = asyncio.Event()
    found = await rig.sessions.list_sessions(device_ids=[DEVICE])
    project, runs = Project(OWNER, None, folder_of("/work/shop")), rig.service._runs
    run = runs.join(project, found, rig.service.deadline(45))
    assert run is not None
    assert runs.join(project, found[:1], rig.service.deadline(0)) is run
    assert set(run.session_ids) == {SESSION, SECOND, THIRD}
    assert run.patience == rig.service.deadline(45)
    await rig.service.stop()


async def test_two_folders_with_the_same_sessions_share_an_overview(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    below = await done(rig.ask("/work/shop"))
    above = await done(rig.ask("/work"))
    assert len(rig.model.overview_calls) == 1
    assert above["untrusted"] == below["untrusted"]
    assert above["overview_made_at"] == below["overview_made_at"]


async def test_a_single_sessions_own_summary_is_the_overview(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop")
    rig.model.session_script = [
        summary_answer(
            "The cart is empty.",
            progress=["Read the store"],
            attention=[{"kind": "waiting", "text": "Which database?"}],
        )
    ]
    result = await done(rig.ask("/work/shop"))
    assert rig.model.overview_calls == []
    assert result["overview_status"] == "current"
    assert result["untrusted"]["overview"] == {
        "text": "The cart is empty.",
        "progress": [{"text": "Read the store", "session_ids": [SESSION]}],
        "conclusions": [],
        "attention": [{"kind": "waiting", "text": "Which database?", "session_ids": [SESSION]}],
    }
    assert result["overview_made_at"] == row_of(result)["summary_made_at"]


async def test_an_overview_is_made_again_only_when_what_it_says_may_have_changed(
    tmp_path: Path,
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    await done(rig.ask("/work/shop"))
    await rig.advance(600)
    rig.change(updated_at=int(rig.clock.now * 1000))
    assert text_of(await done(rig.ask("/work/shop"))) == "overview 1"
    rig.change(title="Another name")
    assert text_of(await done(rig.ask("/work/shop"))) == "overview 2"
    assert "Another name" in rig.model.overview_calls[1]
    assert len(rig.model.session_calls) == 2


async def test_sessions_that_began_to_be_read_too_late_are_waited_for_in_a_second_round(
    tmp_path: Path,
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.model.overview_gate = asyncio.Event()
    first = rig.asking("/work/shop")
    await until(lambda: len(rig.model.overview_calls) == 1)
    # The overview is being written when a third session appears and is asked for.
    rig.open(THIRD, cwd="/work/shop/web")
    rig.say("a question", "an answer", session_id=THIRD)
    rig.model.session_gate = asyncio.Event()
    second = rig.asking("/work/shop")
    await until(lambda: len(rig.model.session_calls) == 3)
    rig.model.overview_gate.set()
    assert text_of(await done(first)) == "overview 1"
    await settle()
    assert not second.done()
    rig.model.session_gate.set()
    await settle()
    # The next overview has to wait for its minute, which this call cannot wait for.
    result = await done(second)
    assert [row["summary_status"] for row in result["sessions"]] == ["current"] * 3
    assert (result["overview_status"], text_of(result)) == ("behind", "overview 1")


# ---- how long a call waits ----


async def test_zero_seconds_answers_at_once_and_the_work_goes_on(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    result = await done(rig.ask("/work/shop", timeout_seconds=0))
    assert (result["status"], result["overview_status"]) == ("updating", "updating")
    assert text_of(result) is None
    assert {row["summary_status"] for row in result["sessions"]} == {"updating"}
    await until(lambda: len(rig.model.overview_calls) == 1)
    await settle()
    later = await done(rig.ask("/work/shop", timeout_seconds=0))
    assert (later["status"], text_of(later)) == ("current", "overview 1")


async def test_a_call_answers_at_its_deadline_with_what_there_is(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop")
    rig.model.session_gate = asyncio.Event()
    call = rig.asking("/work/shop")
    await until(lambda: len(rig.model.session_calls) == 1)
    await rig.advance(44)
    assert not call.done()
    await rig.advance(1)
    result = await done(call)
    row = row_of(result)
    assert (result["status"], row["summary_status"]) == ("updating", "updating")
    assert (row["reason"], row["retry_after_seconds"], row["read_percent"]) == (None, None, 0)
    rig.model.session_gate.set()
    await settle()
    assert (await done(rig.ask("/work/shop")))["status"] == "current"
    assert len(rig.model.session_calls) == 1


async def test_a_first_call_gets_an_interim_overview_of_what_is_ready(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.open(THIRD, cwd="/work/shop/web")
    messages = [person(seq, "x" * 4000) for seq in range(1, 40)]
    rig.add(*messages, person(40, "the last word"), session_id=THIRD)
    # The two short conversations are done; the long one takes two parts and has had its first.
    second_part = rig.model.holding["the last word"] = asyncio.Event()
    call = rig.asking("/work/shop")
    await until(lambda: len(rig.model.session_calls) == 4)
    await rig.advance(45 - OVERVIEW_SECONDS - 1)
    assert rig.model.overview_calls == []
    await rig.advance(1)
    assert len(rig.model.overview_calls) == 1
    # The long conversation counts as far as it was read.
    assert "partly read" in rig.model.overview_calls[0]
    await rig.advance(OVERVIEW_SECONDS)
    result = await done(call)
    assert (result["overview_status"], text_of(result)) == ("updating", "overview 1")
    assert result["overview_made_at"] is not None
    # The real one is not held to an interval from the interim one.
    second_part.set()
    await until(lambda: len(rig.model.overview_calls) == 2)
    await settle()
    later = await done(rig.ask("/work/shop"))
    assert (later["status"], text_of(later)) == ("current", "overview 2")
    assert "partly read" not in rig.model.overview_calls[1]


async def test_a_project_with_an_overview_gets_no_interim_one(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    await done(rig.ask("/work/shop"))
    await rig.advance(61)
    rig.say("the one goes on")
    rig.say("the other goes on", session_id=SECOND)
    # One of the two is done at once and the other is not done in time.
    rig.model.session_answers["the one goes on"] = summary_answer("read on")
    rig.model.holding["the other goes on"] = asyncio.Event()
    call = rig.asking("/work/shop")
    await until(lambda: len(rig.model.session_calls) == 4)
    await rig.advance(45)
    result = await done(call)
    assert (result["overview_status"], text_of(result)) == ("updating", "overview 1")
    assert len(rig.model.overview_calls) == 1
    # What is read so far is told: the old summary, and how much of the conversation it holds.
    one, other = row_of(result), row_of(result, SECOND)
    assert (one["summary_status"], one["untrusted"]["summary"]) == ("current", "read on")
    assert (other["summary_status"], other["read_percent"]) == ("updating", 66)
    assert other["untrusted"]["summary"] in ("summary 1", "summary 2")


async def test_an_overview_that_is_being_written_gets_no_interim_one_beside_it(
    tmp_path: Path,
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.model.overview_gate = asyncio.Event()
    call = rig.asking("/work/shop")
    await until(lambda: len(rig.model.overview_calls) == 1)
    await rig.advance(45 - OVERVIEW_SECONDS)
    assert len(rig.model.overview_calls) == 1
    rig.model.overview_gate.set()
    assert text_of(await done(call)) == "overview 1"


# ---- the intervals ----


async def test_a_session_is_refreshed_once_a_minute_at_most(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop")
    await done(rig.ask("/work/shop"))
    await rig.advance(20)
    rig.say("more")
    row = row_of(await done(rig.ask("/work/shop")))
    assert (row["summary_status"], row["reason"]) == ("behind", "refreshed_recently")
    assert row["retry_after_seconds"] == SESSION_INTERVAL_SECONDS - 20
    assert (row["untrusted"]["summary"], row["read_percent"]) == ("summary 1", 66)
    assert len(rig.model.session_calls) == 1
    await rig.advance(SESSION_INTERVAL_SECONDS - 20)
    assert row_of(await done(rig.ask("/work/shop")))["untrusted"]["summary"] == "summary 2"


async def test_a_caller_a_moment_early_waits_for_the_minute_to_pass(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop")
    await done(rig.ask("/work/shop"))
    await rig.advance(SESSION_INTERVAL_SECONDS - 4)
    rig.say("more")
    call = rig.asking("/work/shop")
    await rig.advance(3)
    assert (call.done(), len(rig.model.session_calls)) == (False, 1)
    await rig.advance(1)
    assert row_of(await done(call))["untrusted"]["summary"] == "summary 2"


# ---- the hour, the calls at once, and the time a piece of work has ----


async def test_an_account_over_its_hour_gets_what_there_is_and_when_to_ask_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model_calls, "HOURLY_CALLS_PER_ACCOUNT", 2)
    rig = await make_rig(tmp_path)
    rig.open()
    rig.add(*(person(seq, "x" * 4000) for seq in range(1, 80)))
    row = row_of(await done(rig.ask()))
    assert (row["summary_status"], row["reason"]) == ("behind", "hourly_limit")
    assert row["retry_after_seconds"] == 3600
    assert row["untrusted"]["summary"] == "summary 2"
    kept = (await rig.stored())[SESSION]
    assert (kept.failures, kept.retry_at) == (0, None)

    await rig.advance(3599)
    assert row_of(await done(rig.ask()))["retry_after_seconds"] == 1
    assert len(rig.model.session_calls) == 2
    await rig.advance(1)
    # It had not reached the end, so it goes on from its cursor.
    row = row_of(await done(rig.ask()))
    assert rig.host.cursors()[-1] == kept.through_seq
    assert row["untrusted"]["summary"] == f"summary {len(rig.model.session_calls)}"


async def test_whoever_has_a_deleted_accounts_name_next_has_a_whole_hour(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model_calls, "HOURLY_CALLS_PER_ACCOUNT", 1)
    rig = await talking_rig(tmp_path, "/work/shop")
    assert (await done(rig.ask("/work/shop")))["status"] == "current"
    await rig.advance(SESSION_INTERVAL_SECONDS)
    rig.say("more")
    assert row_of(await done(rig.ask("/work/shop")))["reason"] == "hourly_limit"
    await rig.service.forget_account(OWNER)
    assert (await done(rig.ask("/work/shop")))["status"] == "current"


async def test_ten_calls_a_minute_never_use_up_the_hour(tmp_path: Path) -> None:
    """Nine sessions that go on and their overview, asked about once a minute."""
    names = [f"session-{number}" for number in range(9)]
    rig = await make_rig(tmp_path)
    for name in names:
        rig.open(name)
    for minute in range(62):
        for name in names:
            rig.say(f"minute {minute}", session_id=name)
        assert (await done(rig.ask()))["status"] == "current"
        await rig.clock.advance(60)
    assert (len(rig.model.session_calls), len(rig.model.overview_calls)) == (9 * 62, 62)


async def test_long_conversations_leave_a_call_free_for_overviews(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    for number in range(6):
        device_id = f"computer-{number}"
        rig.host.online.add(device_id)
        rig.computers.add(device_id, OWNER, device_id)
        rig.open(f"long-{number}", device_id=device_id, cwd="/long")
        rig.say("a question", session_id=f"long-{number}")
    for session_id in (SESSION, SECOND):
        rig.open(session_id, cwd="/work/shop")
        rig.say("a question", session_id=session_id)
    await done(rig.ask("/work/shop"))
    await rig.advance(61)
    rig.change(title="Another name")
    rig.model.session_gate = asyncio.Event()
    rig.model.most_active = 0
    slow = rig.asking("/long")
    await until(lambda: rig.model.active == CONCURRENT_CALLS - CALLS_KEPT_FOR_OVERVIEWS)
    await settle()
    assert rig.model.most_active == CONCURRENT_CALLS - CALLS_KEPT_FOR_OVERVIEWS
    result = await done(rig.ask("/work/shop"))
    assert (result["status"], text_of(result)) == ("current", "overview 2")
    assert rig.model.most_active == CONCURRENT_CALLS
    rig.model.session_gate.set()
    assert (await done(slow))["status"] == "current"


async def test_a_call_the_model_never_ends_is_given_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider may keep the connection alive without answering, and the turn is everybody's."""
    monkeypatch.setattr(model_calls, "MODEL_TIMEOUT_SECONDS", 0.02)
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.model.session_gate = rig.model.overview_gate = asyncio.Event()
    result = await done(rig.ask("/work/shop"))
    assert [row["reason"] for row in result["sessions"]] == ["model_failed"] * 2
    rig.model.session_gate = None
    await rig.advance(BACKOFF_SECONDS[0] + 1)
    result = await done(rig.ask("/work/shop"))
    assert [row["summary_status"] for row in result["sessions"]] == ["current"] * 2
    assert (len(rig.model.overview_calls), result["overview_status"]) == (1, "behind")
    assert rig.model.active == 0


async def test_a_refresh_past_its_time_stops_and_the_next_call_goes_on(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.add(*(person(seq, "x" * 4000) for seq in range(1, 80)))

    def take_ages() -> None:
        rig.clock.now += LAST_CHUNK_SECONDS + 1
        rig.model.on_session = None

    rig.model.on_session = take_ages
    row = row_of(await done(rig.ask()))
    assert len(rig.model.session_calls) == 1
    assert (row["summary_status"], row["reason"]) == ("updating", None)
    assert 0 < row["read_percent"] < 100
    cursor = (await rig.stored())[SESSION].through_seq
    result = await done(rig.ask())
    assert result["status"] == "current"
    assert rig.host.cursors() == [0, cursor]


# ---- how many sessions there are ----


async def test_only_the_newest_sessions_of_a_large_project_are_summarized(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    ids = [f"session-{number:02}" for number in range(SESSIONS_PER_PROJECT + 3)]
    for at, session_id in enumerate(ids):
        rig.open(
            session_id, updated_at=1_788_944_400_000 + at, state="running" if at < 2 else "idle"
        )
        rig.say("a question", session_id=session_id)
    result = await done(rig.ask())
    assert [row["id"] for row in result["sessions"]] == ids[: -SESSIONS_PER_PROJECT - 1 : -1]
    assert (result["sessions_open"], result["more"]) == (len(ids), True)
    # Counted among all of them, listed or not.
    assert result["sessions_running"] == 2
    assert {call["session_id"] for call in rig.host.asks} == set(ids[3:])
    assert result["project"]["computers"] == [{"id": DEVICE, "name": "mac-studio", "online": True}]
