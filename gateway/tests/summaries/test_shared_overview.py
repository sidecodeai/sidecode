"""A74: one overview is written for all the projects of an account that hold the same sessions.

A folder, that folder on one computer and the folder above it are three projects. Asked about at
once, they would each be told the same, so the ones that come while the model writes it wait for it.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from rc_gateway.board.llm import ModelFailure
from rc_gateway.index import IndexedSession

from .fakes import (
    DEVICE,
    OWNER,
    PATIENCE,
    THIRD,
    Frame,
    Rig,
    done,
    settle,
    talking_rig,
    text_of,
    until,
)

FOLDERS = ("/work/shop", "/work/shop/api", "/work/shop/web")


async def asked_three_ways(
    tmp_path: Path, sessions: int = 2
) -> tuple[Rig, list[asyncio.Task[Frame]]]:
    """Three calls about the same sessions, at once, while the model holds what it is asked."""
    rig = await talking_rig(tmp_path, *FOLDERS[:sessions])
    rig.model.overview_gate = asyncio.Event()
    calls = [
        rig.asking("/work/shop"),
        rig.asking("/work/shop", computer_id=DEVICE),
        rig.asking("/work"),
    ]
    await until(lambda: rig.model.overview_calls != [])
    await settle()
    return rig, calls


def let_through(rig: Rig) -> None:
    """Have the model answer what it holds now, and hold what it is asked next."""
    held, rig.model.overview_gate = rig.model.overview_gate, asyncio.Event()
    assert held is not None
    held.set()


async def test_three_ways_to_ask_at_once_are_one_overview(tmp_path: Path) -> None:
    rig, calls = await asked_three_ways(tmp_path)
    assert len(rig.model.overview_calls) == 1
    let_through(rig)
    results = [await done(call) for call in calls]
    assert [(result["status"], text_of(result)) for result in results] == [
        ("current", "overview 1")
    ] * 3
    assert len({result["overview_made_at"] for result in results}) == 1
    assert len(rig.model.overview_calls) == 1


async def test_one_of_other_sessions_is_written_beside_it(tmp_path: Path) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api", "/work/docs")
    rig.model.overview_gate = asyncio.Event()
    calls = [rig.asking("/work/shop"), rig.asking("/work")]
    await until(lambda: len(rig.model.overview_calls) == 2)
    let_through(rig)
    assert {text_of(await done(call)) for call in calls} == {"overview 1", "overview 2"}


async def test_when_it_fails_the_next_one_writes_it_and_the_last_shares_that(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, calls = await asked_three_ways(tmp_path)
    looks: list[str] = []
    look = rig.sessions.get

    async def looked(session_id: str) -> IndexedSession | None:
        looks.append(session_id)
        return await look(session_id)

    monkeypatch.setattr(rig.sessions, "get", looked)
    await settle()
    # Whoever waits does nothing meanwhile.
    assert looks == []
    rig.model.overview_script = [ModelFailure("no")]
    let_through(rig)
    answered, waiting = await asyncio.wait(
        calls, timeout=PATIENCE, return_when=asyncio.FIRST_COMPLETED
    )
    [failed] = [call.result() for call in answered]
    assert (failed["overview_status"], failed["overview_reason"]) == ("behind", "model_failed")
    assert text_of(failed) is None
    await until(lambda: len(rig.model.overview_calls) == 2)
    await settle()
    looks.clear()
    await settle()
    assert (looks, len(rig.model.overview_calls)) == ([], 2)
    let_through(rig)
    for call in waiting:
        result = await done(call)
        assert (result["status"], text_of(result)) == ("current", "overview 2")
    assert len(rig.model.overview_calls) == 2


async def test_a_model_that_keeps_failing_is_asked_once_for_each(tmp_path: Path) -> None:
    rig, calls = await asked_three_ways(tmp_path)
    rig.model.overview_script = [ModelFailure("no")] * 9
    assert rig.model.overview_gate is not None
    rig.model.overview_gate.set()
    results = [await done(call) for call in calls]
    assert {result["overview_reason"] for result in results} == {"model_failed"}
    await settle()
    assert len(rig.model.overview_calls) == 3


async def test_a_session_that_leaves_has_it_begun_again_once(tmp_path: Path) -> None:
    rig, calls = await asked_three_ways(tmp_path, sessions=3)
    rig.change(THIRD, archived=True)
    await until(lambda: len(rig.model.overview_calls) == 2)
    await settle()
    let_through(rig)
    results = [await done(call) for call in calls]
    assert {text_of(result) for result in results} == {"overview 2"}
    assert {(result["status"], result["sessions_open"]) for result in results} == {("current", 2)}
    assert len(rig.model.overview_calls) == 2


async def test_nobody_goes_on_waiting_when_the_account_is_disabled(tmp_path: Path) -> None:
    rig, calls = await asked_three_ways(tmp_path)
    rig.service.end_account(OWNER)
    assert {text_of(await done(call)) for call in calls} == {None}
    let_through(rig)
    await settle()
    assert (len(rig.model.overview_calls), rig.model.active) == (1, 0)
