"""A62, A74: one brief page of a session's history, as the boards and the summaries ask for it."""

from __future__ import annotations

from typing import Any

import pytest

from rc_gateway.board.history import read_page
from rc_gateway.board.limits import HISTORY_PAGE_EVENTS, HISTORY_PAGE_SECONDS

from .fakes import DEVICE, SESSION, person

Frame = dict[str, Any]


class Computer:
    def __init__(self, reply: Frame | None) -> None:
        self.reply = reply
        self.asked: list[tuple[str, Frame, float]] = []

    async def ask(self, device_id: str, request: Frame, timeout: float) -> Frame | None:
        self.asked.append((device_id, request, timeout))
        return self.reply


def page(*events: Any, **fields: Any) -> Frame:
    return {"type": "reply", "ok": True, "result": {"events": list(events), **fields}}


@pytest.mark.parametrize("cursor", [{}, {"before_seq": 40}, {"after_seq": 0}])
async def test_a_page_is_asked_for_from_its_cursor(cursor: dict[str, int]) -> None:
    event = person(1, "hello")
    computer = Computer(page(event, "no event", has_more=True))
    assert await read_page(computer.ask, DEVICE, SESSION, cursor) == ([event], True)
    request = {"type": "session.history", "session_id": SESSION, "limit": HISTORY_PAGE_EVENTS}
    assert computer.asked == [
        (DEVICE, {**request, "brief": True, **cursor}, HISTORY_PAGE_SECONDS),
    ]


async def test_a_page_has_the_size_and_the_time_it_is_asked_with() -> None:
    computer = Computer(page(person(1, "x" * 1000)))
    cursor = {"after_seq": 7}
    found = await read_page(
        computer.ask, DEVICE, SESSION, cursor, limit=50, seconds=3, max_bytes=2000
    )
    assert found is not None and found[1] is False
    [(_, request, timeout)] = computer.asked
    assert (request["limit"], timeout) == (50, 3)
    assert await read_page(computer.ask, DEVICE, SESSION, cursor, max_bytes=1000) is None


@pytest.mark.parametrize(
    "reply",
    [
        None,
        {"type": "reply", "ok": False, "error": {"code": "not_found"}},
        {"type": "reply", "ok": True},
        {"type": "reply", "ok": True, "result": {"events": "none"}},
    ],
)
async def test_an_answer_without_events_is_no_page(reply: Frame | None) -> None:
    assert await read_page(Computer(reply).ask, DEVICE, SESSION, {}) is None
