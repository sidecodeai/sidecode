"""A83: what takes a suggestion away: a conversation that goes on, the preference, the session, the
device, the account, and the gateway's own end. What is held is forgotten, and what is being made
ends."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest

from rc_gateway.board.llm import BoardModel
from rc_gateway.board.policy import BoardRefusal

from ..board.fakes import DEVICE, OWNER, SESSION, FakeModel, settle, until
from ..conftest import fake_app
from .fakes import OTHER_DEVICE, TEXT, Rig, make_rig

#: What ends the first session's suggestion, and what a request that waits for it is told.
ENDINGS: dict[str, tuple[Callable[[Rig], None], str]] = {
    "preference": (lambda rig: rig.service.end_account(OWNER), "off"),
    "account": (lambda rig: rig.service.forget_account(OWNER), "off"),
    "device": (lambda rig: rig.service.forget_device(DEVICE), "not_waiting"),
    "session": (lambda rig: rig.host.session_drop_listeners[0](SESSION), "not_waiting"),
}


@pytest.mark.parametrize("ending", ENDINGS)
async def test_what_is_held_is_forgotten_and_the_rest_is_kept(ending: str) -> None:
    rig = make_rig()
    rig.preferences.turn(True, "grace")
    theirs = rig.also("g1", username="grace", device=OTHER_DEVICE)
    await rig.get()
    await rig.get(theirs, "grace")
    ENDINGS[ending][0](rig)
    await rig.get(theirs, "grace")
    assert len(rig.model.calls) == 2
    await rig.get()
    assert len(rig.model.calls) == 3


@pytest.mark.parametrize("ending", ENDINGS)
async def test_one_being_made_ends_before_the_model_has_anything(ending: str) -> None:
    end, reason = ENDINGS[ending]
    rig = make_rig()
    rig.host.gate = asyncio.Event()
    connection = fake_app(OWNER)
    identifier = await rig.ask(connection)
    await until(lambda: bool(rig.host.asks))
    end(rig)
    assert (await rig.answered(connection, identifier))["result"] == {
        "text": None,
        "reason": reason,
    }
    rig.host.gate.set()
    await settle()
    assert rig.model.calls == []


@pytest.mark.parametrize("state", ["running", "needs_input", "readonly", "stopped"])
async def test_a_conversation_that_goes_on_leaves_nothing_held(state: str) -> None:
    rig = make_rig()
    theirs = rig.also("s2")
    await rig.get()
    await rig.get(theirs)
    rig.reports(state, 3)
    assert len(rig.service._held) == 1
    await rig.get(theirs)
    assert len(rig.model.calls) == 2


async def test_one_being_made_ends_when_the_conversation_goes_on() -> None:
    rig = make_rig()
    rig.model.gate = asyncio.Event()
    connection = fake_app(OWNER)
    identifier = await rig.ask(connection)
    await until(lambda: bool(rig.model.calls))
    rig.reports("running", 3)
    assert (await rig.answered(connection, identifier))["result"]["reason"] == "not_waiting"
    rig.model.gate.set()
    await settle()
    assert len(rig.service._held) == 0


async def test_a_session_that_stays_at_rest_keeps_its_suggestion() -> None:
    """Its number grows without a turn: with a title, a status, or a report the device gives."""
    rig = make_rig()
    await rig.get()
    rig.reports("idle", 6)
    assert (await rig.get())["text"] == TEXT
    assert len(rig.model.calls) == 1


async def test_a_device_that_comes_back_does_not_make_the_same_state_payable_again() -> None:
    rig = make_rig()
    for _ in range(3):
        assert (await rig.get())["text"] == TEXT
        rig.reports("idle", 2)
        await rig.service.on_device_online(DEVICE, {SESSION})
    assert (await rig.get())["text"] == TEXT
    assert len(rig.model.calls) == 1


@pytest.mark.parametrize("became", ["further", "at work", "gone"])
async def test_what_went_on_while_its_device_was_away_leaves_nothing_held(became: str) -> None:
    rig = make_rig()
    same, theirs = rig.also("s2"), rig.also("s3", device=OTHER_DEVICE)
    for session_id in (SESSION, same, theirs):
        await rig.get(session_id)
    if became != "gone":
        state, last_seq = ("idle", 9) if became == "further" else ("running", 2)
        rig.sessions.put(SESSION, state=state, last_seq=last_seq)
    await rig.service.on_device_online(DEVICE, {same} if became == "gone" else {SESSION, same})
    assert len(rig.service._held) == 2
    await rig.get(same)
    await rig.get(theirs)
    assert len(rig.model.calls) == 3


async def test_a_request_that_waits_for_the_device_is_answered_when_it_is_back() -> None:
    rig = make_rig()
    rig.host.gate = asyncio.Event()
    connection = fake_app(OWNER)
    identifier = await rig.ask(connection)
    await until(lambda: bool(rig.host.asks))
    await rig.service.on_device_online(DEVICE, {SESSION})
    rig.host.gate.set()
    assert (await rig.answered(connection, identifier))["result"]["text"] == TEXT


async def test_an_answer_that_comes_after_the_end_is_not_held() -> None:
    rig = make_rig()
    rig.model.gate = asyncio.Event()
    connection = fake_app(OWNER)
    identifier = await rig.ask(connection)
    await until(lambda: bool(rig.model.calls))
    rig.service.end_account(OWNER)
    rig.model.gate.set()
    assert (await rig.answered(connection, identifier))["result"]["reason"] == "off"
    assert (await rig.get())["text"] == TEXT
    assert len(rig.model.calls) == 2


async def test_turning_it_off_does_not_give_the_minute_back() -> None:
    rig = make_rig()
    for number in range(10):
        await rig.get(rig.also(f"s{number}"))
    rig.service.end_account(OWNER)
    assert (await rig.get())["reason"] == "rate_limited"
    # Whoever has the name after the account was deleted starts anew.
    rig.service.forget_account(OWNER)
    assert (await rig.get())["text"] == TEXT


class Slow:
    """A policy whose answer the test holds back, as making an account's token takes a while."""

    def __init__(self, model: FakeModel) -> None:
        self.model = model
        self.gate = asyncio.Event()
        self.asked = self.answered = 0
        self.closed = False

    async def quick(self, username: str) -> str | None:
        return None

    async def admit(self, username: str) -> BoardModel:
        self.asked += 1
        await self.gate.wait()
        self.answered += 1
        raise BoardRefusal("quota_exceeded")

    async def close(self) -> None:
        self.closed = True


async def test_a_question_under_way_is_never_left_half_answered() -> None:
    policies: list[Slow] = []

    def slow(model: FakeModel) -> Slow:
        policies.append(Slow(model))
        return policies[0]

    rig = make_rig(policy=slow)
    (policy,) = policies
    connection = fake_app(OWNER)
    identifier = await rig.ask(connection)
    await until(lambda: policy.asked == 1)
    rig.service.end_account(OWNER)
    assert (await rig.answered(connection, identifier))["result"]["reason"] == "off"
    policy.gate.set()
    await until(lambda: policy.answered == 1)
    assert (await rig.get())["reason"] == "quota_exceeded"
    assert policy.asked == 1


async def test_a_gateway_that_stops_ends_every_request_and_closes_the_policy() -> None:
    policies: list[Slow] = []

    def slow(model: FakeModel) -> Slow:
        policies.append(Slow(model))
        policies[0].gate.set()
        return policies[0]

    rig = make_rig(policy=slow)
    rig.host.gate = asyncio.Event()
    await rig.ask(fake_app(OWNER))
    await rig.service.stop()
    assert rig.host.session_drop_listeners == [] and rig.host.session_listeners == []
    assert policies[0].closed
    rig.host.gate.set()
    await settle()
    assert rig.host.sent == [] and rig.model.calls == []
