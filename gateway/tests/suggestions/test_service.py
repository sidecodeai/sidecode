"""A83: what `suggestion.get` is answered, in which order things are asked, and how often."""

from __future__ import annotations

import asyncio

import pytest

from rc_gateway.board.llm import BoardModel, Completion, ModelFailure
from rc_gateway.board.policy import BoardRefusal
from rc_gateway.suggestions import runner
from rc_gateway.suggestions.limits import (
    CALLS_PER_MINUTE,
    HISTORY_EVENTS,
    READS_PER_DEVICE,
    REFUSAL_SECONDS,
    WAITING_PER_CONNECTION,
)

from ..board.fakes import (
    DEVICE,
    OWN_COMMANDS,
    OWNER,
    SESSION,
    FakeModel,
    OwnCommand,
    person,
    reply,
    settle,
    until,
)
from ..conftest import fake_app
from .fakes import OTHER_DEVICE, TEXT, Rig, answer, make_rig, waiting

NONE = {"text": None, "reason": "none"}
SUGGESTED = {"text": TEXT, "reason": None}


def without(reason: str) -> dict[str, str | None]:
    return {"text": None, "reason": reason}


class Policy:
    """A deployment's policy that says what the test tells it to, and counts what it is asked."""

    def __init__(self, model: FakeModel) -> None:
        self.model = model
        self.no: str | None = None
        self.refuses: Exception | None = None
        self.admits = 0
        self.gate: asyncio.Event | None = None
        self.closed = False

    async def quick(self, username: str) -> str | None:
        return self.no

    async def admit(self, username: str) -> BoardModel:
        self.admits += 1
        if self.gate is not None:
            await self.gate.wait()
        if self.refuses is not None:
            raise self.refuses
        return self.model

    async def close(self) -> None:
        self.closed = True


def ruled() -> tuple[Rig, Policy]:
    made: list[Policy] = []

    def policy(model: FakeModel) -> Policy:
        made.append(Policy(model))
        return made[0]

    return make_rig(policy=policy), made[0]


# ---- one suggestion ----


async def test_a_session_that_waits_gets_the_models_reply() -> None:
    rig = make_rig()
    assert await rig.get() == SUGGESTED
    (asked,) = rig.host.asks
    assert asked == {
        "type": "session.history",
        "session_id": SESSION,
        "limit": HISTORY_EVENTS,
        "brief": True,
    }
    assert "AGENT: Fixed. Should I run the full suite?" in rig.model.conversation()


async def test_a_model_that_names_none_suggests_nothing() -> None:
    rig = make_rig()
    rig.model.script = [answer(None)]
    assert await rig.get() == NONE


async def test_an_answer_that_is_not_one_line_the_person_could_send_is_none() -> None:
    for raw in ("no json at all", answer("/clear"), answer("a\nb"), answer("Fix the flaky test")):
        rig = make_rig()
        rig.model.script = [raw]
        assert await rig.get() == NONE
        # It is this state's answer, as any other is.
        assert await rig.get() == NONE
        assert len(rig.model.calls) == 1


async def test_a_request_without_a_session_and_one_without_an_id() -> None:
    rig = make_rig()
    connection = fake_app(OWNER)
    await rig.service.handle_app_frame(connection, {"type": "suggestion.get", "id": "a"})
    assert (await rig.answered(connection, "a"))["error"]["code"] == "bad_request"
    await rig.service.handle_app_frame(
        connection, {"type": "suggestion.get", "session_id": SESSION}
    )
    await settle()
    assert len(rig.host.sent) == 1 and rig.host.asks == []


async def test_another_accounts_session_is_not_found_as_an_unknown_one_is() -> None:
    rig = make_rig()
    rig.preferences.turn(True, "eve")
    connection = fake_app("eve")
    theirs = await rig.answered(connection, await rig.ask(connection))
    unknown = await rig.answered(connection, await rig.ask(connection, "nowhere"))
    assert theirs["error"] == unknown["error"] and theirs["error"]["code"] == "not_found"
    assert rig.host.asks == [] and rig.model.calls == []


async def test_the_socket_is_not_kept_waiting_for_an_answer() -> None:
    rig = make_rig()
    rig.host.gate = asyncio.Event()
    connection = fake_app(OWNER)
    identifier = await rig.ask(connection)
    await until(lambda: bool(rig.host.asks))
    assert rig.host.sent == []
    rig.host.gate.set()
    assert (await rig.answered(connection, identifier))["result"] == SUGGESTED


async def test_a_failure_nobody_foresaw_is_an_answer_too(monkeypatch: pytest.MonkeyPatch) -> None:
    rig = make_rig()
    rig.model.script = [RuntimeError("boom")]
    assert await rig.get() == without("model_failed")

    async def broken(session_id: str) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(rig.sessions, "get", broken)
    connection = fake_app(OWNER)
    frame = await rig.answered(connection, await rig.ask(connection))
    assert frame["error"]["code"] == "internal"


# ---- nothing is read for whoever may not have one ----


async def test_an_account_that_did_not_turn_it_on_is_off() -> None:
    rig, policy = ruled()
    rig.preferences.turn(False)
    assert await rig.get() == without("off")
    assert rig.host.asks == [] and rig.model.calls == [] and policy.admits == 0


@pytest.mark.parametrize(
    "reason",
    ["subscription_required", "quota_exceeded", "billing_not_configured", "unsupported"],
)
async def test_the_policy_is_asked_before_the_device(reason: str) -> None:
    rig, policy = ruled()
    policy.no = reason
    assert await rig.get() == without(reason)
    assert policy.admits == 0
    policy.no, policy.refuses = None, BoardRefusal(reason)
    assert await rig.get() == without(reason)
    assert rig.host.asks == [] and rig.model.calls == []


async def test_a_refusal_answers_for_a_minute() -> None:
    rig, policy = ruled()
    policy.refuses = BoardRefusal("quota_exceeded")
    for _ in range(3):
        assert await rig.get() == without("quota_exceeded")
    assert policy.admits == 1
    policy.refuses = None
    await rig.clock.advance(REFUSAL_SECONDS)
    assert await rig.get() == SUGGESTED


async def test_a_refusal_of_the_models_own_answers_for_a_minute_too() -> None:
    rig, policy = ruled()
    rig.model.script = [BoardRefusal("quota_exceeded")]
    assert await rig.get() == without("quota_exceeded")
    assert await rig.get() == without("quota_exceeded")
    assert len(rig.model.calls) == 1 and policy.admits == 1


async def test_a_policy_that_cannot_tell_now_is_a_failure_and_not_held() -> None:
    rig, policy = ruled()
    policy.refuses = ModelFailure("the provider is away")
    assert await rig.get() == without("model_failed")
    policy.refuses = None
    assert await rig.get() == SUGGESTED


# ---- the moment ----


@pytest.mark.parametrize("state", ["running", "needs_approval", "needs_input", "stopped"])
async def test_a_session_not_at_rest_is_not_read(state: str) -> None:
    rig = make_rig()
    rig.sessions.put(state=state, last_seq=2)
    assert await rig.get() == without("not_waiting")
    assert rig.host.asks == []


async def test_a_session_with_a_queued_message_is_not_read() -> None:
    rig = make_rig()
    rig.host.queues[SESSION] = {"kind": "queue", "pending": [{"text": "next"}]}
    assert await rig.get() == without("not_waiting")
    rig.host.queues[SESSION] = {"kind": "queue", "pending": []}
    rig.sessions.put(last_seq=2).summary["queued"] = 1
    assert await rig.get() == without("not_waiting")
    assert rig.host.asks == []


async def test_a_round_without_an_answer_calls_no_model_and_is_not_held() -> None:
    rig = make_rig()
    rig.host.history[SESSION] = [person(1, "Fix it")]
    rig.sessions.put(last_seq=1)
    assert await rig.get() == without("not_waiting")
    assert rig.model.calls == []
    rig.host.history[SESSION] = waiting()
    assert await rig.get() == SUGGESTED


async def test_a_device_that_is_away_or_does_not_answer() -> None:
    rig = make_rig()
    rig.host.online.clear()
    assert await rig.get() == without("device_offline")
    assert rig.host.asks == []
    rig.host.online.add(DEVICE)
    for failing in ("silent", "error"):
        rig.host.failing = failing
        assert await rig.get() == without("history_unavailable")
    rig.host.failing = None
    assert rig.model.calls == []
    assert await rig.get() == SUGGESTED


# ---- once for one state ----


async def test_the_same_state_is_read_and_asked_once() -> None:
    rig = make_rig()
    for _ in range(3):
        assert await rig.get() == SUGGESTED
    assert len(rig.host.asks) == len(rig.model.calls) == 1


async def test_nothing_to_suggest_is_held_as_well() -> None:
    rig = make_rig()
    rig.model.script = [answer(None)]
    for _ in range(3):
        assert await rig.get() == NONE
    assert len(rig.model.calls) == 1


async def test_a_session_that_went_on_is_asked_about_again() -> None:
    rig = make_rig()
    rig.model.script = [answer("First"), answer("Second")]
    assert (await rig.get())["text"] == "First"
    rig.goes_on(5)
    assert (await rig.get())["text"] == "Second"
    assert len(rig.model.calls) == 2


async def test_a_number_that_went_on_over_the_same_events_calls_no_model() -> None:
    rig = make_rig()
    assert await rig.get() == SUGGESTED
    rig.sessions.put(last_seq=3)
    assert await rig.get() == SUGGESTED
    assert await rig.get() == SUGGESTED
    assert len(rig.host.asks) == 2 and len(rig.model.calls) == 1


@pytest.mark.parametrize("command", OWN_COMMANDS)
async def test_a_command_the_device_answered_keeps_the_suggestion(command: OwnCommand) -> None:
    rig = make_rig()
    rig.model.script = [answer("First"), answer("Second")]
    assert (await rig.get())["text"] == "First"
    for start in (3, 6):
        asked = command(start)
        rig.host.history[SESSION].extend(asked)
        rig.sessions.put(last_seq=int(asked[-1]["seq"]))
        for _ in range(2):
            assert (await rig.get())["text"] == "First"
    # Each was looked at once, and only what the agent says next is a new state.
    assert len(rig.host.asks) == 3 and len(rig.model.calls) == 1
    rig.goes_on(10)
    assert (await rig.get())["text"] == "Second"


@pytest.mark.parametrize("command", OWN_COMMANDS)
async def test_a_command_during_the_turn_does_not_reach_the_model(command: OwnCommand) -> None:
    rig = make_rig()
    rig.host.history[SESSION] = [person(1, "Fix it"), *command(2), reply(5, "Fixed. Commit?")]
    rig.sessions.put(last_seq=5)
    # The person's message is the one before the command, which is not suggested to them again.
    rig.model.script = [answer("Fix it")]
    assert await rig.get() == NONE
    assert "USER: Fix it\nAGENT: Fixed. Commit?" in rig.model.conversation()


async def test_an_answer_with_nothing_in_it_is_paid_for_once() -> None:
    rig = make_rig()
    rig.model.script = [ModelFailure("an empty answer", answered=True)]
    for _ in range(5):
        assert await rig.get() == NONE
    assert len(rig.model.calls) == 1
    # The next state of the conversation is another question.
    rig.goes_on(5)
    assert await rig.get() == SUGGESTED


async def test_a_failure_is_tried_again_by_the_next_request() -> None:
    rig = make_rig()
    rig.model.script = [ModelFailure("away")]
    assert await rig.get() == without("model_failed")
    assert await rig.get() == SUGGESTED


async def test_requests_at_the_same_time_share_one_answer() -> None:
    rig = make_rig()
    rig.model.gate = asyncio.Event()
    phones = [fake_app(OWNER) for _ in range(4)]
    asked = [(phone, await rig.ask(phone)) for phone in phones]
    await until(lambda: bool(rig.model.calls))
    rig.model.gate.set()
    for phone, identifier in asked:
        assert (await rig.answered(phone, identifier))["result"] == SUGGESTED
    assert len(rig.host.asks) == len(rig.model.calls) == 1


async def test_a_request_about_a_newer_state_waits_and_asks_about_that() -> None:
    rig = make_rig()
    rig.model.script = [answer("First"), answer("Second")]
    rig.model.gate = asyncio.Event()
    early, late = fake_app(OWNER), fake_app(OWNER)
    first = await rig.ask(early)
    await until(lambda: len(rig.model.calls) == 1)
    rig.goes_on(5)
    second = await rig.ask(late)
    await settle()
    assert len(rig.model.calls) == 1
    rig.model.gate.set()
    assert (await rig.answered(early, first))["result"]["text"] == "First"
    assert (await rig.answered(late, second))["result"]["text"] == "Second"


# ---- how often, and how long ----


async def test_an_account_has_ten_model_calls_a_minute() -> None:
    rig = make_rig()
    sessions = [rig.also(f"s{number}") for number in range(CALLS_PER_MINUTE + 1)]
    *within, over = sessions
    for session_id in within:
        assert await rig.get(session_id) == SUGGESTED
    reads = len(rig.host.asks)
    assert await rig.get(over) == without("rate_limited")
    # Over the limit nothing is read, and what is held is still told.
    assert len(rig.host.asks) == reads
    assert await rig.get(within[0]) == SUGGESTED
    # Another account has its own.
    rig.preferences.turn(True, "grace")
    assert await rig.get(rig.also("g1", username="grace"), "grace") == SUGGESTED
    await rig.clock.advance(60)
    assert await rig.get(over) == SUGGESTED


async def test_sessions_asked_about_together_stay_under_the_limits() -> None:
    rig = make_rig()
    rig.host.gate = asyncio.Event()
    asked = []
    for number in range(CALLS_PER_MINUTE + 3):
        phone = fake_app(OWNER)
        asked.append((phone, await rig.ask(phone, rig.also(f"s{number}"))))
    await until(lambda: len(rig.host.asks) == READS_PER_DEVICE)
    await settle()
    assert len(rig.host.asks) == READS_PER_DEVICE
    rig.host.gate.set()
    results = [(await rig.answered(phone, identifier))["result"] for phone, identifier in asked]
    assert rig.host.most_reading == READS_PER_DEVICE
    # The call is counted before the device is asked, so nothing is read for one too many.
    assert results.count(SUGGESTED) == len(rig.model.calls) == CALLS_PER_MINUTE
    assert len(rig.host.asks) == CALLS_PER_MINUTE
    assert results.count(without("rate_limited")) == 3


async def test_a_device_that_reconnects_holds_up_no_other_of_the_account() -> None:
    """A read waits through the hub's grace for its device, for up to a minute."""
    rig = make_rig()
    rig.host.graces[OTHER_DEVICE] = back = asyncio.Event()
    connection = fake_app(OWNER)
    for number in range(READS_PER_DEVICE + 1):
        await rig.ask(connection, rig.also(f"s{number}", device=OTHER_DEVICE))
    await settle()
    assert await rig.get() == SUGGESTED
    assert rig.host.replies(connection) == []
    back.set()
    await until(lambda: len(rig.host.replies(connection)) == READS_PER_DEVICE + 1)


async def test_a_plan_that_ends_while_the_device_reconnects_reads_and_calls_nothing() -> None:
    rig, policy = ruled()
    rig.host.graces[DEVICE] = back = asyncio.Event()
    connection = fake_app(OWNER)
    identifier = await rig.ask(connection)
    await settle()
    assert policy.admits == 1 and rig.host.replies(connection) == []
    policy.no = "subscription_required"
    back.set()
    reply = await rig.answered(connection, identifier)
    assert reply["result"] == without("subscription_required")
    assert rig.host.asks == [] and rig.model.calls == []


async def test_a_plan_that_ends_while_others_are_read_reads_no_more_and_calls_nothing() -> None:
    """Those read already are not handed to the model, and those behind them are not read."""
    rig, policy = ruled()
    rig.host.gate = asyncio.Event()
    connection = fake_app(OWNER)
    asked = [
        await rig.ask(connection, rig.also(f"s{number}")) for number in range(READS_PER_DEVICE + 2)
    ]
    await settle()
    assert policy.admits > 0 and len(rig.host.asks) == READS_PER_DEVICE
    policy.no = "subscription_required"
    rig.host.gate.set()
    for identifier in asked:
        reply = await rig.answered(connection, identifier)
        assert reply["result"] == without("subscription_required")
    assert len(rig.host.asks) == READS_PER_DEVICE and rig.model.calls == []


async def test_a_plan_that_ends_while_the_model_answers_lets_it_finish() -> None:
    rig, policy = ruled()
    rig.model.gate = asyncio.Event()
    connection = fake_app(OWNER)
    identifier = await rig.ask(connection)
    await until(lambda: bool(rig.model.calls))
    policy.no = "subscription_required"
    rig.model.gate.set()
    assert (await rig.answered(connection, identifier))["result"] == SUGGESTED


async def test_another_accounts_history_does_not_wait() -> None:
    rig = make_rig()
    rig.preferences.turn(True, "grace")
    rig.host.gate = asyncio.Event()
    phone, other = fake_app(OWNER), fake_app("grace")
    for number in range(READS_PER_DEVICE + 1):
        await rig.ask(phone, rig.also(f"s{number}"))
    await rig.ask(other, rig.also("g1", username="grace"))
    await until(lambda: len(rig.host.asks) == READS_PER_DEVICE + 1)
    rig.host.gate.set()


async def test_a_history_that_was_read_for_nothing_counts_too() -> None:
    rig = make_rig()
    rig.host.history[SESSION] = [person(1, "Fix it")]
    for _ in range(CALLS_PER_MINUTE):
        assert await rig.get() == without("not_waiting")
    assert await rig.get() == without("rate_limited")
    assert len(rig.host.asks) == CALLS_PER_MINUTE and rig.model.calls == []


async def test_a_device_that_is_away_costs_the_account_nothing_of_the_minute() -> None:
    rig = make_rig()
    rig.host.online.clear()
    for _ in range(CALLS_PER_MINUTE):
        assert await rig.get() == without("device_offline")
    rig.host.online.add(DEVICE)
    assert await rig.get() == SUGGESTED


async def test_a_socket_has_only_so_many_requests_waiting() -> None:
    rig = make_rig()
    rig.host.gate = asyncio.Event()
    connection, other = fake_app(OWNER), fake_app(OWNER)
    first = [await rig.ask(connection) for _ in range(WAITING_PER_CONNECTION)]
    # However many more come, they are answered on the spot, whatever they ask about.
    more = [await rig.ask(connection, "nowhere") for _ in range(500)]
    assert len(rig.service._waiting) == WAITING_PER_CONNECTION
    told = {frame["id"]: frame["result"] for frame in rig.host.replies(connection)}
    assert told == dict.fromkeys(more, without("rate_limited"))
    # Another socket has its own, and the first has room again once it was answered.
    elsewhere = await rig.ask(other)
    rig.host.gate.set()
    for phone, identifier in [(connection, one) for one in first] + [(other, elsewhere)]:
        assert (await rig.answered(phone, identifier))["result"] == SUGGESTED
    await until(lambda: len(rig.service._waiting) == 0)
    assert (await rig.answered(connection, await rig.ask(connection)))["result"] == SUGGESTED


async def test_the_requests_of_a_closed_socket_end_and_the_others_are_answered() -> None:
    rig = make_rig()
    rig.host.gate = asyncio.Event()
    gone, stays = fake_app(OWNER), fake_app(OWNER)
    await rig.ask(gone)
    identifier = await rig.ask(stays)
    await until(lambda: bool(rig.host.asks))
    rig.service.on_app_detached(gone)
    await until(lambda: len(rig.service._waiting) == 1)
    rig.host.gate.set()
    assert (await rig.answered(stays, identifier))["result"] == SUGGESTED
    assert rig.host.replies(gone) == []


async def test_a_model_that_takes_too_long_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "MODEL_TIMEOUT_SECONDS", 0.02)
    rig = make_rig()
    rig.model.gate = asyncio.Event()
    assert await rig.get() == without("model_failed")


async def test_the_answer_of_a_model_that_was_cut_off_is_read_like_any_other() -> None:
    class Cut(FakeModel):
        async def complete(self, messages: object) -> Completion:
            return Completion('{"reply": "Yes, r', cut_off=True)

    rig = make_rig(policy=lambda _: Policy(Cut()))
    assert await rig.get() == NONE
