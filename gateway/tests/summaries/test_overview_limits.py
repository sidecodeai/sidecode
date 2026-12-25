"""A74: what keeps a project from a new overview, how a call is told, and how many are kept."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest

from rc_gateway.board.llm import ModelFailure
from rc_gateway.summaries import calls as model_calls
from rc_gateway.summaries import overview as overview_module
from rc_gateway.summaries import prompt
from rc_gateway.summaries.limits import (
    BACKOFF_SECONDS,
    OVERVIEW_SECONDS,
    PROJECT_INTERVAL_SECONDS,
    READING_SECONDS,
)
from rc_gateway.summaries.summary import Summary

from .fakes import (
    DEVICE,
    SECOND,
    SESSION,
    THIRD,
    Frame,
    Rig,
    done,
    make_rig,
    row_of,
    settle,
    summary_answer,
    talking_rig,
    text_of,
    until,
)


def said_of(result: Frame) -> tuple[str, str | None, int | None]:
    """How far a result says its overview goes, why no further, and when to ask again."""
    names = ("overview_status", "overview_reason", "overview_retry_after_seconds")
    status, reason, seconds = (result[name] for name in names)
    return status, reason, seconds


async def rig_of_projects(tmp_path: Path, *folders: str) -> Rig:
    """Two sessions in each folder, so that each project has an overview of its own."""
    rig = await make_rig(tmp_path)
    for folder in folders:
        for name in (f"{folder}/a", f"{folder}/b"):
            rig.open(name, cwd=folder)
            rig.say("a question", session_id=name)
    return rig


# ---- the interval ----


async def test_an_overview_too_soon_for_a_call_is_held_back_and_the_old_one_shown(
    tmp_path: Path,
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    await done(rig.ask("/work/shop"))
    await rig.advance(20)
    rig.open(THIRD, cwd="/work/shop/web")
    rig.say("a question", "an answer", session_id=THIRD)
    result = await done(rig.ask("/work/shop"))
    assert said_of(result) == ("behind", "refreshed_recently", PROJECT_INTERVAL_SECONDS - 20)
    assert (result["status"], text_of(result)) == ("behind", "overview 1")
    assert row_of(result, THIRD)["summary_status"] == "current"
    # Nothing starts by itself when the minute is over; the next call does it.
    await rig.advance(PROJECT_INTERVAL_SECONDS)
    assert len(rig.model.overview_calls) == 1
    assert text_of(await done(rig.ask("/work/shop"))) == "overview 2"


async def test_an_overview_a_call_can_still_see_is_waited_for(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    await done(rig.ask("/work/shop"))
    await rig.advance(40)
    rig.open(THIRD, cwd="/work/shop/web")
    rig.say("a question", "an answer", session_id=THIRD)
    call = rig.asking("/work/shop")
    await rig.advance(PROJECT_INTERVAL_SECONDS - 41)
    assert (call.done(), len(rig.model.overview_calls)) == (False, 1)
    await rig.advance(1)
    result = await done(call)
    assert (result["status"], text_of(result)) == ("current", "overview 2")


# ---- the hour ----


async def test_an_overview_counts_in_the_hour_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model_calls, "HOURLY_CALLS_PER_ACCOUNT", 2)
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    result = await done(rig.ask("/work/shop"))
    assert [row["summary_status"] for row in result["sessions"]] == ["current"] * 2
    assert said_of(result) == ("behind", "hourly_limit", 3600)
    assert result["status"] == "behind"
    assert (text_of(result), result["overview_made_at"]) == (None, None)


# ---- a model that fails ----


@pytest.mark.parametrize("answer", [ModelFailure("no"), "no JSON", ValueError("a bug")])
async def test_an_overview_that_failed_leaves_the_old_one(
    tmp_path: Path, answer: str | Exception
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    await done(rig.ask("/work/shop"))
    await rig.advance(61)
    rig.say("more")
    rig.model.overview_script = [answer]
    result = await done(rig.ask("/work/shop"))
    assert said_of(result) == ("behind", "model_failed", BACKOFF_SECONDS[0])
    assert (result["status"], text_of(result)) == ("behind", "overview 1")
    assert row_of(result)["summary_status"] == "current"


async def test_a_model_that_keeps_failing_is_asked_less_and_less(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.model.overview_script = [ModelFailure("no")] * 4
    asked: list[int] = []
    for minute in range(60):
        before = len(rig.model.overview_calls)
        assert said_of(await done(rig.ask("/work/shop")))[:2] == ("behind", "model_failed")
        asked += [minute] * (len(rig.model.overview_calls) - before)
        await rig.clock.advance(60)
    assert asked == [0, 1, 6, 36]
    await rig.advance(BACKOFF_SECONDS[-1])
    result = await done(rig.ask("/work/shop"))
    assert (said_of(result), text_of(result)) == (("current", None, None), "overview 5")
    # A success is the end of it: the next failure is the first one again.
    await rig.advance(PROJECT_INTERVAL_SECONDS)
    rig.say("more")
    rig.model.overview_script = [ModelFailure("no")]
    result = await done(rig.ask("/work/shop"))
    assert said_of(result) == ("behind", "model_failed", BACKOFF_SECONDS[0])


async def test_an_interim_overview_that_failed_counts_too(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api", "/work/shop/web")
    rig.say("the last word", session_id=THIRD)
    last = rig.model.holding["the last word"] = asyncio.Event()
    rig.model.overview_script = [ModelFailure("no")]
    call = rig.asking("/work/shop")
    await until(lambda: len(rig.model.session_calls) == 3)
    await rig.advance(45 - OVERVIEW_SECONDS)
    await until(lambda: len(rig.model.overview_calls) == 1)
    await settle()
    last.set()
    result = await done(call)
    assert [row["summary_status"] for row in result["sessions"]] == ["current"] * 3
    assert said_of(result) == ("behind", "model_failed", BACKOFF_SECONDS[0])
    assert (text_of(result), len(rig.model.overview_calls)) == (None, 1)


async def test_a_project_whose_overview_failed_gets_no_interim_one_either(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api", "/work/shop/web")
    rig.say("the last word", session_id=THIRD)
    rig.model.holding["the last word"] = asyncio.Event()
    rig.model.overview_script = [ModelFailure("no")]
    await done(rig.ask("/work/shop", timeout_seconds=0))
    await until(lambda: len(rig.model.session_calls) == 3)
    # The work waits for the long one no longer, and its overview of the other two fails.
    await rig.advance(READING_SECONDS)
    await until(lambda: len(rig.model.overview_calls) == 1)
    await settle()
    call = rig.asking("/work/shop")
    await settle()
    await rig.advance(45)
    result = await done(call)
    assert (result["overview_status"], text_of(result)) == ("updating", None)
    assert len(rig.model.overview_calls) == 1


# ---- no reason of its own ----


async def test_an_overview_that_is_current_or_on_its_way_has_no_reason(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    soon = await done(rig.ask("/work/shop", timeout_seconds=0))
    assert said_of(soon) == ("updating", None, None)
    assert said_of(await done(rig.ask("/work/shop"))) == ("current", None, None)


async def test_the_whole_goes_as_far_as_what_is_furthest_behind(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    await done(rig.ask("/work/shop"))
    await rig.advance(20)
    rig.say("more")
    result = await done(rig.ask("/work/shop"))
    # The overview has all that the summaries have, and one of those is not as far as it could be.
    assert said_of(result) == ("current", None, None)
    assert [row["summary_status"] for row in result["sessions"]] == ["current", "behind"]
    assert result["status"] == "behind"


async def test_without_a_summary_to_make_one_of_the_rows_say_why(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.host.online.discard(DEVICE)
    result = await done(rig.ask("/work/shop"))
    assert (said_of(result), text_of(result)) == (("behind", None, None), None)
    assert [row["reason"] for row in result["sessions"]] == ["computer_offline"] * 2


async def test_one_that_a_summary_went_past_while_the_call_looked_is_updating(
    tmp_path: Path,
) -> None:
    """Another project's call had the session read. Nothing keeps the next call from this one."""
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    await done(rig.ask("/work/shop"))
    await rig.advance(PROJECT_INTERVAL_SECONDS)
    entry = rig.service._book.get(SESSION)
    assert entry is not None
    looks = iter((False, True))

    def read_meanwhile() -> None:
        if next(looks, False):
            entry.row = replace(entry.row, summary=Summary("read meanwhile"))

    rig.sessions.before_list = read_meanwhile
    result = await done(rig.ask("/work/shop"))
    assert row_of(result)["untrusted"]["summary"] == "read meanwhile"
    assert (said_of(result), text_of(result)) == (("updating", None, None), "overview 1")
    assert text_of(await done(rig.ask("/work/shop"))) == "overview 2"


# ---- how much one is made of ----


async def test_the_session_that_was_quiet_longest_is_cut_short_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    for session_id, name in ((SESSION, "one"), (SECOND, "other")):
        rig.say(f"the {name}", session_id=session_id)
        rig.model.session_answers[f"the {name}"] = summary_answer(
            f"where the {name} stands", conclusions=[f"what the {name} found"]
        )
    await done(rig.ask("/work/shop"))
    whole = rig.model.overview_calls[0]
    assert "what the one found" in whole and "what the other found" in whole
    monkeypatch.setattr(prompt, "CHUNK_CHARS", len(whole) - 1)
    await rig.advance(PROJECT_INTERVAL_SECONDS)
    # The session that is older by its beginning is the one that went on.
    rig.change(state="running", updated_at=int(rig.clock.now * 1000))
    await done(rig.ask("/work/shop"))
    given = rig.model.overview_calls[1]
    for said in ("where the one stands", "what the one found", "where the other stands"):
        assert said in given
    assert "what the other found" not in given


# ---- how many are kept ----


async def test_the_overview_used_least_recently_makes_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(overview_module, "OVERVIEWS_PER_ACCOUNT", 2)
    rig = await rig_of_projects(tmp_path, "/one", "/two", "/three")
    for folder in ("/one", "/two", "/one", "/three"):
        assert (await done(rig.ask(folder)))["status"] == "current"
    assert len(rig.model.overview_calls) == 3
    assert text_of(await done(rig.ask("/one"))) == "overview 1"
    assert text_of(await done(rig.ask("/two"))) == "overview 4"


async def test_asking_about_many_projects_with_nothing_new_costs_nothing(tmp_path: Path) -> None:
    folders = [f"/work/{number}" for number in range(30)]
    rig = await rig_of_projects(tmp_path, *folders)
    first = [await done(rig.ask(folder)) for folder in folders]
    assert (len(rig.model.session_calls), len(rig.model.overview_calls)) == (60, 30)
    await rig.advance(3600)
    assert [await done(rig.ask(folder)) for folder in folders] == first
    assert (len(rig.model.session_calls), len(rig.model.overview_calls)) == (60, 30)
