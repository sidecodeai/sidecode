"""A83: how far back a conversation is read, so that the person's last words are in it."""

from __future__ import annotations

import pytest

from rc_gateway.board.policy import BoardRefusal
from rc_gateway.suggestions import reading
from rc_gateway.suggestions.limits import (
    HISTORY_EVENTS,
    HISTORY_PAGES,
    HISTORY_SECONDS,
    MODEL_LEAST_SECONDS,
    MODEL_TIMEOUT_SECONDS,
    OLDER_SECONDS,
    WHOLE_SECONDS,
)
from rc_gateway.suggestions.reading import read_newest
from rc_gateway.suggestions.runner import model_seconds

from ..board.fakes import DEVICE, OWNER, SESSION, Event, FakeHost, Frame, person, reply, tool

#: The seconds a phone waits for the reply of a request the gateway answers itself.
APP_SECONDS = 20


class Device:
    """One session of a device, which notes each request with the seconds it was given."""

    def __init__(self, events: list[Event]) -> None:
        self.host = FakeHost()
        self.host.own(SESSION, OWNER)
        self.host.history[SESSION] = events
        self.asked: list[tuple[int | None, float]] = []
        #: The pages it gives before it gives none.
        self.pages = HISTORY_PAGES
        #: What the clock says, and the seconds the device takes for each page.
        self.now = 1000.0
        self.takes = 0.0
        self.refuses: BoardRefusal | None = None

    async def ask(self, device_id: str, request: Frame, seconds: float) -> Frame | None:
        if self.refuses is not None and self.asked:
            raise self.refuses
        assert request["limit"] == HISTORY_EVENTS and request["brief"] is True
        self.asked.append((request.get("before_seq"), seconds))
        self.now += self.takes
        if len(self.asked) > self.pages:
            return None
        return await self.host.ask_device(device_id, request, seconds)

    async def read(self) -> tuple[list[Event], bool] | None:
        return await read_newest(self.ask, DEVICE, SESSION)


def worked(steps: int) -> list[Event]:
    """One message of the person, ``steps`` tools the agent used for it, and its answer."""
    tools = [tool(2 + step, f"step {step}") for step in range(steps)]
    return [person(1, "Move it to the new router"), *tools, reply(2 + steps, "Done. Go on?")]


def seqs(events: list[Event]) -> list[int]:
    return sorted(event["seq"] for event in events)


async def test_a_page_with_the_persons_words_is_all_that_is_read() -> None:
    device = Device([*worked(300), person(400, "And the tests?"), reply(401, "They pass.")])
    found = await device.read()
    assert found is not None and found[1] is False
    assert device.asked == [(None, HISTORY_SECONDS)]


async def test_a_long_round_is_read_back_to_the_persons_words() -> None:
    device = Device(worked(HISTORY_EVENTS + 50))
    found = await device.read()
    assert found is not None
    events, reached_start = found
    assert reached_start is True and seqs(events) == list(range(1, HISTORY_EVENTS + 53))
    oldest_of_the_newest = HISTORY_EVENTS + 52 - HISTORY_EVENTS + 1
    assert device.asked == [(None, HISTORY_SECONDS), (oldest_of_the_newest, OLDER_SECONDS)]


async def test_a_round_longer_than_that_is_read_without_them() -> None:
    device = Device(worked(HISTORY_EVENTS * HISTORY_PAGES))
    found = await device.read()
    assert found is not None
    events, reached_start = found
    assert len(device.asked) == HISTORY_PAGES and len(events) == HISTORY_EVENTS * HISTORY_PAGES
    assert reached_start is False and events[0]["kind"] == "tool_call"


async def test_an_older_page_that_cannot_be_had_leaves_what_was_read() -> None:
    device = Device(worked(HISTORY_EVENTS + 50))
    device.pages = 1
    found = await device.read()
    assert found is not None and len(device.asked) == 2
    assert (len(found[0]), found[1]) == (HISTORY_EVENTS, False)


async def test_without_the_newest_page_there_is_nothing() -> None:
    device = Device(worked(3))
    device.pages = 0
    assert await device.read() is None
    assert len(device.asked) == 1


async def test_a_session_nobody_wrote_to_is_read_once() -> None:
    device = Device([tool(1, "make"), reply(2, "Done.")])
    assert await device.read() == ([*device.host.history[SESSION]], True)
    assert len(device.asked) == 1


async def test_a_plan_that_ends_between_two_pages_ends_the_reading() -> None:
    device = Device(worked(HISTORY_EVENTS + 50))
    device.refuses = BoardRefusal("subscription_required")
    with pytest.raises(BoardRefusal):
        await device.read()
    assert len(device.asked) == 1


@pytest.mark.parametrize(
    ("newest_took", "older_has"),
    [(HISTORY_SECONDS - 5, [OLDER_SECONDS]), (HISTORY_SECONDS - 1, [1]), (HISTORY_SECONDS, [])],
)
async def test_an_older_page_has_only_what_the_newest_left(
    monkeypatch: pytest.MonkeyPatch, newest_took: float, older_has: list[float]
) -> None:
    device = Device(worked(HISTORY_EVENTS + 50))
    device.takes = newest_took
    monkeypatch.setattr(reading, "monotonic", lambda: device.now)
    found = await device.read()
    assert found is not None and len(found[0]) >= HISTORY_EVENTS
    assert [seconds for _, seconds in device.asked] == [HISTORY_SECONDS, *older_has]


def test_an_app_still_waits_when_everything_took_its_time() -> None:
    assert HISTORY_SECONDS + model_seconds(HISTORY_SECONDS) <= WHOLE_SECONDS < APP_SECONDS


def test_the_model_has_what_the_reading_left() -> None:
    assert model_seconds(0) == model_seconds(WHOLE_SECONDS - 10) == MODEL_TIMEOUT_SECONDS == 10
    assert model_seconds(WHOLE_SECONDS - 8) == 8
    # A wait for the plan or for other readings of the device is nobody's fault, and it still gets
    # the time it needs: its answer is held for the next request.
    assert model_seconds(60) == MODEL_LEAST_SECONDS
