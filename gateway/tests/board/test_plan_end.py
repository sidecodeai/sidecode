"""A62: an account whose plan ends while its board's update waits, for the device or for its turn at
the model. What is under way may finish; nothing more is read or called."""

from __future__ import annotations

import asyncio
from pathlib import Path

from rc_gateway.board.limits import (
    CONCURRENT_CALLS,
    HISTORY_PAGE_EVENTS,
    TURN_END_DEBOUNCE_SECONDS,
)
from rc_gateway.board.policy import BoardRefusal

from .fakes import (
    DEVICE,
    SESSION,
    FakeModel,
    Policy,
    Rig,
    answer,
    make_rig,
    person,
    reply,
    rounds,
    settle,
    told,
    until,
)

ENDED = {"state": "unavailable", "reason": "subscription_required"}


async def ruled(tmp_path: Path) -> tuple[Rig, Policy]:
    """A board that has fallen behind, and the policy its account is under."""
    made: list[Policy] = []

    def policy(model: FakeModel) -> Policy:
        made.append(Policy(model))
        return made[0]

    rig = await make_rig(tmp_path, policy=policy)
    behind(rig)
    return rig, made[0]


def behind(rig: Rig, session_id: str = SESSION) -> None:
    events = rounds(2)
    rig.host.own(session_id)
    rig.host.history[session_id] = events
    rig.sessions.put(session_id, last_seq=events[-1]["seq"])


async def test_while_the_device_reconnects_nothing_is_read(tmp_path: Path) -> None:
    rig, policy = await ruled(tmp_path)
    rig.host.graces[DEVICE] = back = asyncio.Event()
    connection = rig.app()
    await rig.get(connection)
    await until(lambda: policy.admits == 1)
    await settle()
    policy.no = "subscription_required"
    back.set()
    assert (await told(rig, connection, "unavailable"))["status"] == ENDED
    assert rig.host.asks == [] and rig.model.calls == []
    # A refusal is no failure: the update earns no back-off, and runs when the plan is back.
    row = await rig.store.get(SESSION)
    assert row is not None and (row.failures, row.retry_at, row.checked_seq) == (0, None, 0)


async def test_while_a_page_is_read_no_other_is_and_the_model_is_not_called(
    tmp_path: Path,
) -> None:
    rig, policy = await ruled(tmp_path)
    # One round so long that the first page does not hold its beginning.
    last = HISTORY_PAGE_EVENTS + 10
    long = [reply(seq, "still going") for seq in range(2, last + 1)]
    rig.host.history[SESSION] = [person(1, "one long request"), *long]
    rig.sessions.put(last_seq=last)
    rig.host.gate = asyncio.Event()
    connection = rig.app()
    await rig.get(connection)
    await until(lambda: len(rig.host.asks) == 1)
    policy.no = "subscription_required"
    rig.host.gate.set()
    assert (await told(rig, connection, "unavailable"))["status"] == ENDED
    assert len(rig.host.asks) == 1 and rig.model.calls == []


async def test_while_others_are_at_the_model_they_finish_and_no_more_are_called(
    tmp_path: Path,
) -> None:
    rig, policy = await ruled(tmp_path)
    rig.model.gate = asyncio.Event()
    rig.model.otherwise = answer((None, "todo", "Fix the login bug"))
    sessions = [f"s{number}" for number in range(CONCURRENT_CALLS + 1)]
    connections = {session: rig.app(subscribed=[session]) for session in sessions}
    for session, connection in connections.items():
        behind(rig, session)
        await rig.get(connection, session)
    await until(lambda: len(rig.model.calls) == CONCURRENT_CALLS)
    await until(lambda: len(rig.host.asks) == len(sessions))
    await settle()
    policy.no = "subscription_required"
    rig.model.gate.set()
    await until(lambda: all(_last(rig, session) != "updating" for session in sessions))
    states = [_last(rig, session) for session in sessions]
    assert states.count("current") == len(rig.model.calls) == CONCURRENT_CALLS
    assert states.count("unavailable") == 1


async def test_an_allowance_that_is_back_is_not_held_to_the_refusal_before_it(
    tmp_path: Path,
) -> None:
    rig, policy = await ruled(tmp_path)
    policy.refuses = BoardRefusal("quota_exceeded")
    connection = rig.app()
    await rig.get(connection)
    await told(rig, connection, "unavailable")
    policy.refuses = None
    rig.turn_ends(last_seq=6)
    await rig.advance(TURN_END_DEBOUNCE_SECONDS)
    await told(rig, connection, "current")
    assert len(rig.model.calls) == 1


def _last(rig: Rig, session_id: str) -> str:
    """The state the session's newest `board.updated` says."""
    said = [frame for frame in rig.host.updates() if frame["session_id"] == session_id]
    return str(said[-1]["status"]["state"]) if said else "updating"
