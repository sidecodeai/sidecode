"""A74: an overview comes in time, however busy its sessions are and however long one is."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from rc_gateway.summaries.limits import (
    CONCURRENT_CALLS,
    CONCURRENT_REFRESHES,
    LAST_CHUNK_SECONDS,
    OVERVIEW_SECONDS,
    OVERVIEW_TURN_SECONDS,
    READING_SECONDS,
    REFRESHES_PER_ACCOUNT,
)

from ..board.fakes import person
from .fakes import (
    SECOND,
    SESSION,
    THIRD,
    Rig,
    done,
    make_rig,
    row_of,
    settle,
    summary_answer,
    text_of,
    until,
)

#: What each session says first, and what the model makes of it.
WORDS = {SESSION: "the oldest one", SECOND: "the middle one", THIRD: "the newest one"}


async def rig_of(tmp_path: Path, *session_ids: str) -> Rig:
    """Sessions of one folder, each with words of its own that its summary repeats."""
    rig = await make_rig(tmp_path)
    for session_id in session_ids:
        rig.open(session_id, title=f"Title of {WORDS[session_id]}")
        rig.say(WORDS[session_id], session_id=session_id)
        rig.model.session_answers[WORDS[session_id]] = summary_answer(f"of {WORDS[session_id]}")
    return rig


def hold(rig: Rig, words: str) -> asyncio.Event:
    """Keep the model from answering over a conversation with ``words`` in it."""
    gate = rig.model.holding[words] = asyncio.Event()
    return gate


async def model_asked(rig: Rig, times: int) -> None:
    """Wait until the model was asked over that many parts of conversations."""
    await until(lambda: len(rig.model.session_calls) == times)


async def at_rest(rig: Rig, *, but: str) -> None:
    """Wait until nothing is under way but the reading of one session and what waits for it."""

    def check() -> bool:
        runs = rig.service._runs._runs.values()
        writing = [
            run for run in runs if not run.reading or (run.interim and not run.interim.done())
        ]
        reading = [entry.session_id for entry in rig.service._book if entry.refreshing]
        return not writing and set(reading) <= {but}

    await until(check)


# ---- sessions that never rest ----


async def test_what_later_calls_bring_does_not_keep_the_overview_waiting(tmp_path: Path) -> None:
    rig = await rig_of(tmp_path, SESSION, SECOND)
    middle = hold(rig, WORDS[SECOND])
    await done(rig.ask(timeout_seconds=0))
    await model_asked(rig, 2)
    await rig.advance(61)
    # The first session goes on and is read again before the second one is done.
    rig.say("it goes on")
    more = hold(rig, "it goes on")
    call = rig.asking()
    await model_asked(rig, 3)
    middle.set()
    await until(lambda: len(rig.model.overview_calls) == 1)
    assert f"of {WORDS[SESSION]}" in rig.model.overview_calls[0]
    assert f"of {WORDS[SECOND]}" in rig.model.overview_calls[0]
    # The call that brought it waits for it all the same, in the next piece of work.
    await settle()
    assert not call.done()
    more.set()
    result = await done(call)
    assert [row["summary_status"] for row in result["sessions"]] == ["current"] * 2
    assert row_of(result)["untrusted"]["summary"] == "summary 3"
    assert (result["overview_status"], text_of(result)) == ("behind", "overview 1")


async def test_a_call_that_has_all_it_found_does_not_wait_for_what_came_since(
    tmp_path: Path,
) -> None:
    rig = await rig_of(tmp_path, SESSION, SECOND)
    middle = hold(rig, WORDS[SECOND])
    await done(rig.ask(timeout_seconds=0))
    await model_asked(rig, 2)
    await rig.advance(61)
    call = rig.asking()
    await settle()
    # Another call finds that the first session went on, and has it read again.
    rig.say("it goes on")
    hold(rig, "it goes on")
    await done(rig.ask(timeout_seconds=0))
    await model_asked(rig, 3)
    middle.set()
    result = await done(call)
    assert (result["status"], text_of(result)) == ("current", "overview 1")


# ---- a session that takes long to read ----


async def test_an_overview_is_written_of_what_there_is_when_reading_takes_too_long(
    tmp_path: Path,
) -> None:
    rig = await rig_of(tmp_path, SESSION, SECOND, THIRD)
    newest = hold(rig, WORDS[THIRD])
    await done(rig.ask(timeout_seconds=0))
    await model_asked(rig, 3)
    await rig.advance(READING_SECONDS - 1)
    assert rig.model.overview_calls == []
    await rig.advance(1)
    await until(lambda: len(rig.model.overview_calls) == 1)
    assert f"of {WORDS[SECOND]}" in rig.model.overview_calls[0]
    assert WORDS[THIRD] not in rig.model.overview_calls[0]
    # The long one is still being read, and needs nobody to wait for it.
    newest.set()
    await settle()
    result = await done(rig.ask(timeout_seconds=0))
    assert (row_of(result, THIRD)["summary_status"], len(rig.model.session_calls)) == ("current", 3)


async def test_a_session_that_takes_long_does_not_hold_the_others_news_back(
    tmp_path: Path,
) -> None:
    rig = await rig_of(tmp_path, SESSION, SECOND, THIRD)
    hold(rig, WORDS[THIRD])
    for minute in range(7):
        rig.say(f"news of minute {minute}")
        rig.model.session_answers[f"news of minute {minute}"] = summary_answer(f"news {minute}")
        await done(rig.ask(timeout_seconds=0))
        await at_rest(rig, but=THIRD)
        await rig.advance(60)
        await at_rest(rig, but=THIRD)
    # The second call's interim one of the first summaries, and then one each time two minutes of
    # reading were over, with what was new by then.
    told = [re.findall(r'"news (\d)"', given) for given in rig.model.overview_calls]
    assert told == [[], ["1"], ["3"], ["5"]]


async def test_an_overview_that_could_not_be_begun_in_time_is_left_to_the_next_call(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    late, *others = [f"/work/{number}" for number in range(CONCURRENT_CALLS + 1)]
    for folder in (late, *others):
        for name in (f"{folder}/a", f"{folder}/b"):
            rig.open(name, cwd=folder)
            rig.say("a question", session_id=name)
    await done(rig.ask(late))
    await rig.advance(61)
    # The other projects' overviews take every call there is.
    rig.model.overview_gate = asyncio.Event()
    for folder in others:
        await done(rig.ask(folder, timeout_seconds=0))
    await until(lambda: len(rig.model.overview_calls) == 1 + CONCURRENT_CALLS)
    rig.change(f"{late}/a", title="Another name")
    await done(rig.ask(late, timeout_seconds=0))
    await settle()
    await rig.advance(OVERVIEW_TURN_SECONDS + 1)
    rig.model.overview_gate.set()
    await settle()
    assert len(rig.model.overview_calls) == 1 + CONCURRENT_CALLS
    # Nothing was begun, so nothing has to pass before the next one is.
    result = await done(rig.ask(late))
    assert (result["status"], text_of(result)) == ("current", f"overview {CONCURRENT_CALLS + 2}")


# ---- the first calls ----


async def test_a_later_call_gets_an_interim_overview_though_one_session_was_ready_first(
    tmp_path: Path,
) -> None:
    rig = await rig_of(tmp_path, SESSION, SECOND, THIRD)
    hold(rig, WORDS[SESSION])
    middle = hold(rig, WORDS[SECOND])
    first = rig.asking()
    await model_asked(rig, 3)
    await rig.advance(45)
    result = await done(first)
    # One session's own summary stands in for the overview, and is no reason to do without one.
    assert (result["overview_status"], text_of(result)) == ("updating", f"of {WORDS[THIRD]}")
    middle.set()
    second = rig.asking()
    await settle()
    await rig.advance(45 - OVERVIEW_SECONDS)
    await until(lambda: len(rig.model.overview_calls) == 1)
    await rig.advance(OVERVIEW_SECONDS)
    result = await done(second)
    assert (result["overview_status"], text_of(result)) == ("updating", "overview 1")
    assert f"of {WORDS[SECOND]}" in rig.model.overview_calls[0]


async def test_a_single_sessions_overview_follows_its_summary_while_it_is_read(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    # Three parts, the first of which is answered at once.
    rig.add(*(person(seq, f"word {seq} " + "x" * 4000) for seq in range(1, 61)))
    second, third = hold(rig, "word 40 "), hold(rig, "word 60 ")
    rig.model.session_script = [summary_answer(text) for text in ("one", "two", "three")]
    for parts, text, following in ((2, "one", second), (3, "two", third)):
        call = rig.asking()
        await model_asked(rig, parts)
        await rig.advance(45)
        result = await done(call)
        assert result["overview_status"] == "updating"
        assert (row_of(result)["untrusted"]["summary"], text_of(result)) == (text, text)
        following.set()
    result = await done(rig.ask())
    assert (result["status"], text_of(result)) == ("current", "three")


# ---- how many are read at once ----


def open_many(rig: Rig, username: str, sessions: int) -> list[str]:
    """Sessions of one account on a computer of its own, each with something said in it."""
    computer = f"{username}s-mac"
    rig.computers.add(computer, username, computer)
    rig.host.online.add(computer)
    names = [f"{username}/{number}" for number in range(sessions)]
    for name in names:
        rig.open(name, username=username, device_id=computer)
        rig.say("a question", session_id=name)
    return names


async def test_only_so_many_sessions_are_read_at_once_over_the_gateway(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    people = ("ada", "bob", "cleo")
    names = [name for person in people for name in open_many(rig, person, 5)]
    rig.model.session_gate = asyncio.Event()
    calls = [rig.asking(username=person) for person in people]
    await until(lambda: len(rig.host.asks) == CONCURRENT_REFRESHES)
    await settle()
    # The others hold nothing in memory while they wait.
    assert len(rig.host.asks) == CONCURRENT_REFRESHES
    soon = await done(rig.ask(username="cleo", timeout_seconds=0))
    assert {row["summary_status"] for row in soon["sessions"]} == {"updating"}
    rig.model.session_gate.set()
    assert [(await done(call))["status"] for call in calls] == ["current"] * 3
    assert len(rig.host.asks) == len(names)


async def test_one_account_leaves_places_for_the_others(tmp_path: Path) -> None:
    assert (REFRESHES_PER_ACCOUNT, CONCURRENT_REFRESHES) == (4, 8)
    rig = await make_rig(tmp_path)
    many = open_many(rig, "ada", CONCURRENT_REFRESHES)
    one = open_many(rig, "bob", 1)
    rig.model.session_gate = asyncio.Event()
    first = rig.asking(username="ada")
    await until(lambda: len(rig.host.asks) == REFRESHES_PER_ACCOUNT)
    await settle()
    assert len(rig.host.asks) == REFRESHES_PER_ACCOUNT
    # The account whose sessions wait for each other keeps nobody else's waiting.
    second = rig.asking(username="bob")
    await until(lambda: rig.host.cursors(one[0]) == [0])
    rig.model.session_gate.set()
    assert [(await done(call))["status"] for call in (first, second)] == ["current"] * 2
    assert len(rig.host.asks) == len(many) + len(one)


async def test_a_session_whose_turn_comes_too_late_has_not_failed(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    for number in range(REFRESHES_PER_ACCOUNT):
        rig.open(f"long-{number}", cwd="/long")
        rig.say("a long story", session_id=f"long-{number}")
    rig.open()
    rig.say("a question")
    long = hold(rig, "a long story")
    await done(rig.ask("/long", timeout_seconds=0))
    await until(lambda: len(rig.host.asks) == REFRESHES_PER_ACCOUNT)
    await done(rig.ask(timeout_seconds=0))
    # Its time counts from when it was asked for.
    await rig.advance(LAST_CHUNK_SECONDS + 1)
    rig.policy.admits.clear()
    long.set()
    await until(lambda: not any(entry.refreshing for entry in rig.service._book))
    # Nobody was asked for it, neither its computer nor the policy.
    assert (rig.host.cursors(SESSION), rig.policy.admits) == ([], [])
    assert SESSION not in await rig.stored()
    result = await done(rig.ask())
    assert (result["status"], rig.host.cursors(SESSION)) == ("current", [0])
