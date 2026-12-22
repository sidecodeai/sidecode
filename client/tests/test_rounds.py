"""One round of a loop: whatever becomes of it, the loop that asked for it goes on."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from typing import Any

import pytest

from rc_client import rounds
from rc_client.logging_setup import logger
from rc_client.rounds import own_thread, run_round
from tests.process_helpers import SOON, promptly, until

LOG = logger("rc_client.test_rounds")
FAILURE = "the round failed"


def said(caplog: pytest.LogCaptureFixture) -> list[tuple[str, str, dict[str, Any]]]:
    """What the round said: the level, the message and what came with it."""
    return [
        (record.levelname, record.getMessage(), record.__dict__["context"])
        for record in caplog.records
        if record.name == "rc_client.test_rounds"
    ]


async def never() -> None:
    await asyncio.Event().wait()


async def test_a_round_that_ends_gives_its_answer(caplog: pytest.LogCaptureFixture) -> None:
    async def answers() -> int:
        return 7

    assert await run_round(answers, LOG, FAILURE, limit=SOON) == 7
    assert await run_round(answers, LOG, FAILURE, limit=None) == 7
    assert said(caplog) == []


async def test_a_round_that_raises_is_logged_with_what_it_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def raises() -> int:
        raise OSError("unreadable")

    assert await run_round(raises, LOG, FAILURE, limit=SOON, agent="codex") is None

    assert said(caplog) == [("ERROR", FAILURE, {"agent": "codex"})]
    exc_info = caplog.records[-1].exc_info
    assert exc_info is not None and exc_info[0] is OSError


async def test_a_step_that_raises_before_it_waits_for_anything_is_a_round_that_failed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Looking for an agent's program is part of the round, and may fail."""

    def step() -> asyncio.Future[int]:
        raise PermissionError("no such directory for you")

    assert await run_round(step, LOG, FAILURE, limit=SOON) is None

    assert said(caplog) == [("ERROR", FAILURE, {})]


async def test_a_timeout_of_the_rounds_own_is_a_failure_like_any_other(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def times_out() -> int:
        async with asyncio.timeout(0):
            await never()
        return 7

    assert await run_round(times_out, LOG, FAILURE, limit=SOON) is None

    assert said(caplog) == [("ERROR", FAILURE, {})]


async def test_a_round_that_never_ends_is_given_up_and_says_where_it_was(
    caplog: pytest.LogCaptureFixture,
) -> None:
    put_away: list[bool] = []

    async def holds_something() -> None:
        try:
            await never()
        finally:
            put_away.append(True)

    async def loop() -> None:
        await run_round(
            holds_something, LOG, FAILURE, limit=0.05, part=lambda: "adopt", agent="grok"
        )

    await promptly(asyncio.create_task(loop(), name="grok-tick"))

    given_up = {"loop": "grok-tick", "seconds": 0.05, "part": "adopt", "agent": "grok"}
    assert said(caplog) == [("WARNING", "a round took too long and was given up", given_up)]
    assert put_away == [True]


async def test_a_round_that_cannot_be_given_up_says_once_that_it_takes_long(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(rounds, "ROUND_LIMIT", 0.05)
    go_on = asyncio.Event()

    async def takes_long() -> int:
        await go_on.wait()
        return 7

    async def loop() -> int | None:
        return await run_round(
            takes_long, LOG, FAILURE, limit=None, part=lambda: "adopt", agent="grok"
        )

    waiting = asyncio.create_task(loop(), name="terminal-tail")
    await until(lambda: said(caplog) != [])
    await asyncio.sleep(0.15)
    go_on.set()

    assert await promptly(waiting) == 7
    overdue = {"loop": "terminal-tail", "seconds": 0.05, "part": "adopt", "agent": "grok"}
    assert said(caplog) == [
        ("WARNING", "a round is taking too long and is still waited for", overdue)
    ]


async def test_a_round_cancelled_from_inside_does_not_cancel_its_loop(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Closing a connection cancels what is still waiting on it, whoever that is."""

    async def waits_on_a_closed_connection() -> int:
        answer: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        answer.cancel()
        return await answer

    assert await run_round(waits_on_a_closed_connection, LOG, FAILURE, limit=SOON) is None

    assert said(caplog) == [("ERROR", FAILURE, {})]
    task = asyncio.current_task()
    assert task is not None and task.cancelling() == 0


@pytest.mark.parametrize(("limit", "warnings"), [(SOON, 0), (None, 0), (None, 1)])
async def test_cancelling_the_loop_cancels_its_round_and_ends_it(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    limit: float | None,
    warnings: int,
) -> None:
    monkeypatch.setattr(rounds, "ROUND_LIMIT", 0.05 if warnings else SOON)
    order: list[str] = []
    started = asyncio.Event()

    async def takes_its_leave() -> None:
        started.set()
        try:
            await never()
        finally:
            await asyncio.sleep(0.01)
            order.append("round")

    async def loop() -> None:
        try:
            await run_round(takes_its_leave, LOG, FAILURE, limit=limit)
        finally:
            order.append("loop")

    task = asyncio.create_task(loop())
    await until(lambda: started.is_set() and len(said(caplog)) == warnings)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await promptly(task)
    assert order == ["round", "loop"], "what the round holds is put away before the loop has ended"
    assert len(said(caplog)) == warnings


async def test_a_round_that_will_not_be_cancelled_holds_nobody_up(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(rounds, "UNWIND", 0.05)
    leave = asyncio.Event()

    async def stays() -> None:
        while not leave.is_set():
            with contextlib.suppress(asyncio.CancelledError):
                await leave.wait()

    await promptly(run_round(stays, LOG, FAILURE, limit=0.05))
    loop = asyncio.create_task(run_round(stays, LOG, FAILURE, limit=None))
    await asyncio.sleep(0.01)
    loop.cancel()
    with pytest.raises(asyncio.CancelledError):
        await promptly(loop)

    leave.set()
    assert [level for level, _, _ in said(caplog)] == ["WARNING"]


async def test_what_a_round_raises_while_it_is_given_up_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def fails_to_leave() -> None:
        try:
            await never()
        except asyncio.CancelledError:
            raise OSError("the pipe is gone") from None

    await run_round(fails_to_leave, LOG, FAILURE, limit=0.05, agent="codex")

    failed = {"error": "OSError: the pipe is gone", "agent": "codex"}
    assert said(caplog)[1:] == [("ERROR", FAILURE, failed)]


async def test_a_round_that_failed_just_before_its_loop_is_stopped_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    started, go_on = asyncio.Event(), asyncio.Event()

    async def fails() -> None:
        started.set()
        await go_on.wait()
        raise OSError("unreadable")

    loop = asyncio.create_task(run_round(fails, LOG, FAILURE, limit=None))
    await promptly(started.wait())
    # The round goes on first and fails, and the loop is told only that it has to stop.
    go_on.set()
    loop.cancel()

    with pytest.raises(asyncio.CancelledError):
        await promptly(loop)
    assert said(caplog) == [("ERROR", FAILURE, {"error": "OSError: unreadable"})]


async def test_a_round_that_was_left_to_itself_is_logged_when_it_fails_at_last(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(rounds, "UNWIND", 0.05)
    leave = asyncio.Event()

    async def stays() -> None:
        while not leave.is_set():
            with contextlib.suppress(asyncio.CancelledError):
                await leave.wait()
        raise OSError("unreadable")

    await promptly(run_round(stays, LOG, FAILURE, limit=0.05))
    assert [level for level, _, _ in said(caplog)] == ["WARNING"]

    leave.set()

    await until(lambda: len(said(caplog)) == 2)
    assert said(caplog)[1] == ("ERROR", FAILURE, {"error": "OSError: unreadable"})


async def test_file_work_waits_for_its_own_kind_and_for_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rounds, "_THREADS", {})
    over = threading.Event()
    try:
        hangs = asyncio.create_task(own_thread("transcripts", over.wait))
        behind = asyncio.create_task(own_thread("transcripts", int, "7"))

        assert await promptly(own_thread("processes", int, "8")) == 8
        assert not behind.done()
    finally:
        over.set()
    assert await promptly(behind) == 7
    assert await promptly(hangs)


async def test_file_work_that_fails_raises_what_it_raised() -> None:
    with pytest.raises(ValueError, match="seven"):
        await own_thread("transcripts", int, "seven")
