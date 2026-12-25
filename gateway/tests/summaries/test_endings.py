"""A74: whenever a session, a computer or an account ends, nothing of it stays.

The end arrives here at every step of the work: while the computer is asked, as its answer comes
in, while the page is rendered, while the model thinks, as its answer comes in, and while the
summary is written. Whichever it is, nothing is kept or told afterwards.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from collections.abc import Awaitable, Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest

from rc_gateway.board.llm import ModelFailure
from rc_gateway.mcp.tools.errors import ToolFailure
from rc_gateway.summaries.folders import Project, folder_of
from rc_gateway.summaries.store import SummaryStore

from .fakes import (
    DEVICE,
    FOLDER,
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
    summary_answer,
    until,
    written,
)

End = Callable[[Rig], Coroutine[Any, Any, None]]
#: Holds the work of the rig at one step; what it returns lets it go on.
Step = Callable[[Rig, pytest.MonkeyPatch], Awaitable[Callable[[], None]]]


# ---- the ends ----


async def archived(rig: Rig) -> None:
    rig.change(archived=True, control="none", state="stopped")


async def stopped(rig: Rig) -> None:
    rig.change(state="stopped")


async def removed(rig: Rig) -> None:
    rig.remove()


async def computer_removed(rig: Rig) -> None:
    await rig.service.forget_device(DEVICE)


async def account_deleted(rig: Rig) -> None:
    await rig.service.forget_account(OWNER)


async def account_deleted_with_its_sessions(rig: Rig) -> None:
    """The way the gateway does it: the computers go first, and every session on them."""
    await removed(rig)
    await account_deleted(rig)


ENDS = [archived, stopped, removed, computer_removed, account_deleted]


# ---- the steps ----


async def computer_asked(rig: Rig, patch: pytest.MonkeyPatch) -> Callable[[], None]:
    rig.host.gate = asyncio.Event()
    rig.asking()
    await until(lambda: len(rig.host.asks) == 1)
    return rig.host.gate.set


async def page_rendered(rig: Rig, patch: pytest.MonkeyPatch) -> Callable[[], None]:
    reached, going_on = threading.Event(), threading.Event()

    def held(events: object) -> str:
        if events:
            reached.set()
            assert going_on.wait(10)
        return "--- round 1 ---\nUSER: hello" if events else ""

    patch.setattr("rc_gateway.summaries.reader.transcript", held)
    rig.asking()
    await until(reached.is_set)
    return going_on.set


async def model_asked(rig: Rig, patch: pytest.MonkeyPatch) -> Callable[[], None]:
    rig.model.session_gate = asyncio.Event()
    rig.asking()
    await until(lambda: len(rig.model.session_calls) == 1)
    return rig.model.session_gate.set


async def summary_written(rig: Rig, patch: pytest.MonkeyPatch) -> Callable[[], None]:
    reached, going_on = threading.Event(), threading.Event()
    write = SummaryStore._write

    def held(store: SummaryStore, row: object) -> None:
        reached.set()
        assert going_on.wait(10)
        write(store, row)  # type: ignore[arg-type]

    patch.setattr(SummaryStore, "_write", held)
    rig.asking()
    await until(reached.is_set)
    return going_on.set


STEPS = [computer_asked, page_rendered, model_asked, summary_written]


def named(value: object) -> str:
    return getattr(value, "__name__", str(value))


async def answer_of(rig: Rig) -> str:
    """What the call under way told, as text: a result or a refusal."""
    try:
        return json.dumps(await done(rig.calls[0]))
    except ToolFailure as refusal:
        return str(refusal)


async def told_nothing_of_it(rig: Rig) -> None:
    """The call under way answers without the summary."""
    assert "summary 1" not in await answer_of(rig)


async def nothing_left(rig: Rig) -> None:
    """No summary on the disk or in memory, and no work that could still make one."""
    await until(lambda: asyncio.all_tasks() == {asyncio.current_task()})
    assert await rig.stored() == {}
    assert list(rig.service._book) == []


@pytest.mark.parametrize("end", ENDS, ids=named)
@pytest.mark.parametrize("step", STEPS, ids=named)
async def test_an_end_during_a_step_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: Step, end: End
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")
    go_on = await step(rig, monkeypatch)
    asks, calls = len(rig.host.asks), len(rig.model.session_calls)
    ending = asyncio.create_task(end(rig))
    await settle()
    go_on()
    await ending
    await told_nothing_of_it(rig)
    assert (len(rig.host.asks), len(rig.model.session_calls)) == (asks, calls)
    await nothing_left(rig)


@pytest.mark.parametrize("end", ENDS, ids=named)
@pytest.mark.parametrize("step", [computer_asked, model_asked], ids=named)
async def test_an_end_that_comes_in_with_an_answer_is_heard_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: Step, end: End
) -> None:
    """The answer is there and the refresh has not gone on yet: right after the page, and right
    before the write."""
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")
    go_on = await step(rig, monkeypatch)
    calls = len(rig.model.session_calls)
    ending = asyncio.create_task(end(rig))
    go_on()
    await ending
    await told_nothing_of_it(rig)
    assert len(rig.model.session_calls) == calls
    await nothing_left(rig)


@pytest.mark.parametrize("end", ENDS, ids=named)
async def test_an_end_is_final_though_the_model_answers_all_the_same(
    tmp_path: Path, end: End
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")
    rig.model.session_gate, rig.model.deaf = asyncio.Event(), True
    rig.asking()
    await until(lambda: len(rig.model.session_calls) == 1)
    await end(rig)
    await told_nothing_of_it(rig)
    await nothing_left(rig)


@pytest.mark.parametrize(
    "end", [archived, stopped, removed, account_deleted_with_its_sessions], ids=named
)
async def test_an_end_that_comes_in_while_the_call_looks_leaves_nothing_to_read(
    tmp_path: Path, end: End
) -> None:
    """The call has the session as it was, and there was nothing yet for the end to take away."""
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")

    async def finish() -> None:
        rig.sessions.after_list = None
        await end(rig)

    rig.sessions.after_list = finish
    rig.asking()
    await answer_of(rig)
    await settle()
    assert (rig.host.asks, rig.model.session_calls) == ([], [])
    await nothing_left(rig)


# ---- what is there already ----


@pytest.mark.parametrize("end", ENDS, ids=named)
async def test_an_end_takes_the_summary_and_every_overview_that_holds_some_of_it(
    tmp_path: Path, end: End
) -> None:
    rig = await make_rig(tmp_path)
    for session_id, folder in ((SESSION, "/work/shop"), (SECOND, "/work/shop"), (THIRD, "/docs")):
        rig.open(session_id, cwd=folder)
        rig.say("a question", session_id=session_id)
    await done(rig.ask("/work/shop"))
    await done(rig.ask("/work"))
    await done(rig.ask("/docs"))
    assert set(await rig.stored()) == {SESSION, SECOND, THIRD}
    assert len(overviews(rig)) == 3
    await end(rig)
    assert not any(SESSION in kept.session_ids for kept in overviews(rig))
    kept = await rig.stored()
    if end in (archived, stopped, removed):
        assert set(kept) == {SECOND, THIRD}
        rig.host.online.clear()
        result = await done(rig.ask("/work"))
        assert [row["id"] for row in result["sessions"]] == [SECOND]
        assert result["sessions_closed"] == (0 if end is removed else 1)
        # What is left is one session, so its own summary is the overview now.
        assert (
            result["untrusted"]["overview"]["text"]
            == row_of(result, SECOND)["untrusted"]["summary"]
        )
        assert "overview 1" not in json.dumps(result)
    else:
        assert kept == {}


@pytest.mark.parametrize("end", [computer_removed, account_deleted], ids=named)
async def test_a_summary_whose_deletion_failed_goes_with_what_it_belongs_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, end: End
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question")
    await done(rig.ask())

    def fail(store: SummaryStore, session_ids: tuple[str, ...]) -> None:
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(SummaryStore, "_discard", fail)
        await archived(rig)
        await written(rig.service)
    # Nothing in memory knows of it any more, and it is told to nobody.
    assert (list(rig.service._book), set(await rig.stored())) == ([], {SESSION})
    assert (await done(rig.ask()))["sessions"] == []
    await end(rig)
    assert await rig.stored() == {}


async def test_an_overview_is_begun_again_without_a_session_that_left_meanwhile(
    tmp_path: Path,
) -> None:
    rig = await make_rig(tmp_path)
    for session_id in (SESSION, SECOND, THIRD):
        rig.open(session_id, title=f"Title of {session_id[:4]}")
        rig.say("a question", session_id=session_id)
    rig.model.overview_gate = asyncio.Event()
    call = rig.asking()
    await until(lambda: len(rig.model.overview_calls) == 1)
    assert f"Title of {SESSION[:4]}" in rig.model.overview_calls[0]
    await archived(rig)
    await until(lambda: len(rig.model.overview_calls) == 2)
    assert f"Title of {SESSION[:4]}" not in rig.model.overview_calls[1]
    rig.model.overview_gate.set()
    result = await done(call)
    assert (result["status"], result["untrusted"]["overview"]["text"]) == ("current", "overview 2")
    assert [row["id"] for row in result["sessions"]] == [THIRD, SECOND]


@pytest.mark.parametrize("turns", range(13))
async def test_an_overview_that_comes_in_as_a_session_leaves_is_not_kept(
    tmp_path: Path, turns: int
) -> None:
    """The session leaves at one turn of the loop after another: before the model has answered,
    before anybody has heard of the answer, and once the overview is there. The model fails at the
    next one, which would have taken its place."""
    rig = await make_rig(tmp_path)
    rig.model.overview_script = [summary_answer("overview 1"), ModelFailure("busy")]
    for session_id in (SESSION, SECOND, THIRD):
        rig.open(session_id)
        rig.say("a question", session_id=session_id)
    rig.model.overview_gate = asyncio.Event()
    call = rig.asking()
    await until(lambda: len(rig.model.overview_calls) == 1)
    rig.model.overview_gate.set()
    for _ in range(turns):
        await asyncio.sleep(0)
    rig.change(THIRD, archived=True)
    await done(call)
    await settle()
    assert [kept.session_ids for kept in overviews(rig) if THIRD in kept.session_ids] == []


@pytest.mark.parametrize("end", [computer_removed, account_deleted], ids=named)
async def test_an_overview_being_written_is_dropped_with_its_account_or_computer(
    tmp_path: Path, end: End
) -> None:
    rig = await make_rig(tmp_path)
    for session_id in (SESSION, SECOND):
        rig.open(session_id)
        rig.say("a question", session_id=session_id)
    rig.model.overview_gate = asyncio.Event()
    rig.asking()
    await until(lambda: len(rig.model.overview_calls) == 1)
    ending = asyncio.create_task(end(rig))
    rig.model.overview_gate.set()
    await ending
    assert "overview 1" not in await answer_of(rig)
    await nothing_left(rig)


@pytest.mark.parametrize("look", [1, 2])
async def test_a_session_the_index_already_has_as_closed_is_not_told(
    tmp_path: Path, look: int
) -> None:
    """The hub indexes a session before it tells its listeners. A call looks twice."""
    rig = await make_rig(tmp_path)
    for session_id in (SESSION, SECOND):
        rig.open(session_id)
        rig.say("a question", session_id=session_id)
    assert (await done(rig.ask()))["untrusted"]["overview"]["text"] == "overview 1"
    looks = []

    def close() -> None:
        looks.append(1)
        if len(looks) == look:
            rig.sessions.put(SESSION, archived=True)

    rig.sessions.before_list = close
    result = await done(rig.ask(timeout_seconds=0))
    assert [row["id"] for row in result["sessions"]] == [SECOND]
    assert SESSION not in json.dumps(result)
    assert "overview 1" not in json.dumps(result)
    assert result["sessions_closed"] == 1


# ---- a session nothing holds ----


async def test_a_session_let_go_of_keeps_its_summary_for_fifteen_minutes(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question")
    await done(rig.ask())
    rig.change(control="none")
    await rig.advance(899)
    result = await done(rig.ask())
    assert (result["sessions_open"], row_of(result)["summary_status"]) == (1, "current")
    await rig.advance(1)
    assert await rig.stored() == {}
    result = await done(rig.ask())
    assert (result["sessions_open"], result["sessions_closed"], result["sessions"]) == (0, 1, [])
    assert (result["status"], result["untrusted"]["overview"]) == ("current", None)
    assert result["project"]["computers"] == []


async def test_a_session_held_again_stays(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question")
    await done(rig.ask())
    rig.change(control="none")
    await rig.advance(800)
    rig.change(control="terminal")
    await rig.advance(3600)
    assert set(await rig.stored()) == {SESSION}
    # The fifteen minutes start again each time it is let go of.
    rig.change(control="none")
    await rig.advance(899)
    assert set(await rig.stored()) == {SESSION}
    await rig.advance(1)
    assert await rig.stored() == {}


async def test_a_session_let_go_of_without_a_summary_leaves_at_once(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")
    rig.model.session_gate = asyncio.Event()
    call = rig.asking()
    await until(lambda: len(rig.model.session_calls) == 1)
    rig.change(control="none")
    rig.model.session_gate.set()
    result = await done(call)
    assert (result["sessions_open"], result["sessions_closed"]) == (0, 1)
    await nothing_left(rig)


async def test_a_session_nothing_holds_is_not_read_at_all(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.open(control="none")
    rig.say("a question")
    result = await done(rig.ask())
    assert (result["sessions_open"], result["sessions_closed"]) == (0, 1)
    assert rig.host.asks == []


# ---- the end of the gateway, and its start ----


@pytest.mark.parametrize("step", [computer_asked, page_rendered, model_asked], ids=named)
async def test_a_gateway_that_stops_keeps_nothing_unfinished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: Step
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")
    go_on = await step(rig, monkeypatch)
    rig.calls[0].cancel()
    stopping = asyncio.create_task(rig.service.stop())
    await settle()
    go_on()
    await stopping
    await nothing_left(rig)
    assert rig.model.closed
    assert (rig.host.session_listeners, rig.host.session_drop_listeners) == ([], [])


async def test_a_summary_being_written_as_the_gateway_stops_is_kept_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")
    go_on = await summary_written(rig, monkeypatch)
    rig.calls[0].cancel()
    stopping = asyncio.create_task(rig.service.stop())
    await settle()
    go_on()
    await stopping
    kept = (await rig.stored())[SESSION]
    assert (kept.through_seq, kept.checked_seq) == (2, 2)
    assert kept.summary is not None and kept.summary.text == "summary 1"


@pytest.mark.parametrize("leaving", [False, True], ids=["all_stay", "one_leaves"])
async def test_a_gateway_that_stops_waits_for_no_overview_and_begins_no_other(
    tmp_path: Path, leaving: bool
) -> None:
    """Whoever has it written: here it is no project's work, with which it would end by itself, and
    somebody else waits for what comes of it."""
    rig = await make_rig(tmp_path)
    sessions = (SESSION, SECOND, THIRD)
    for session_id in sessions:
        rig.open(session_id)
        rig.say("a question", session_id=session_id)
    await done(rig.ask())
    rig.change(title="Another name")
    rig.model.overview_gate = asyncio.Event()
    write = rig.service._overviews.write_interim
    projects = [Project(OWNER, None, folder_of(folder)) for folder in (FOLDER, "/work")]
    writing = [asyncio.create_task(write(project, sessions)) for project in projects]
    await until(lambda: len(rig.model.overview_calls) == 2)
    await settle()
    if leaving:
        rig.change(THIRD, archived=True)
    await asyncio.wait_for(rig.service.stop(), 1)
    await asyncio.wait_for(asyncio.gather(*writing), 1)
    assert (len(rig.model.overview_calls), rig.model.active) == (2, 0)


async def test_a_restart_goes_on_with_what_was_kept(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    for session_id in (SESSION, SECOND):
        rig.open(session_id)
        rig.say("a question", session_id=session_id)
    before = await done(rig.ask())
    await rig.restart()
    after = await done(rig.ask())
    assert [row["untrusted"]["summary"] for row in after["sessions"]] == [
        row["untrusted"]["summary"] for row in before["sessions"]
    ]
    assert len(rig.model.session_calls) == 2
    # An overview lives in memory only, so it is made again.
    assert after["untrusted"]["overview"]["text"] == "overview 2"


async def test_a_start_drops_what_ended_while_the_gateway_was_down(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    ids = ["open", "archived", "stopped", "gone", "moved", "let-go"]
    for session_id in ids:
        rig.open(session_id)
        rig.say("a question", session_id=session_id)
    await done(rig.ask())
    assert set(await rig.stored()) == set(ids)
    await rig.service.stop()
    rig.sessions.put("archived", archived=True)
    rig.sessions.put("stopped", state="stopped")
    rig.sessions.put("let-go", control="none")
    rig.sessions.rows.pop("gone")
    rig.host.owners["moved"] = (DEVICE, "bob")
    await rig.restart()
    # What nothing holds goes as well: nobody knows how much of its fifteen minutes is over.
    assert set(await rig.stored()) == {"open"}
    result = await done(rig.ask())
    assert ([row["id"] for row in result["sessions"]], result["sessions_closed"]) == (["open"], 3)
