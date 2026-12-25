"""A74: a history is read forwards, and every event of it reaches the model once, in order."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest

from rc_gateway.summaries.limits import CHUNK_CHARS, PAGES_PER_CHUNK
from rc_gateway.summaries.reader import Page, Part, Reader

from ..board.fakes import person, reply, tool

Event = dict[str, Any]
MARK = re.compile(r"m-\d+")


class Computer:
    """A session's history behind pages of ``size`` events."""

    def __init__(self, events: list[Event], *, size: int = 200, last_seq: int = 0) -> None:
        self.events = events
        self.size = size
        self.last_seq = last_seq or max((event["seq"] for event in events), default=0)
        self.asked: list[int] = []
        #: Called before a page is given, with the number of pages asked for so far.
        self.before: Callable[[int], None] | None = None
        self.broken = False

    async def page(self, after_seq: int) -> Page | None:
        self.asked.append(after_seq)
        last_seq = self.last_seq
        if self.before is not None:
            self.before(len(self.asked))
        if self.broken:
            return None
        newer = sorted((e for e in self.events if e["seq"] > after_seq), key=lambda e: e["seq"])
        return Page(newer[: self.size], len(newer) > self.size, last_seq)


async def every_part(computer: Computer, after_seq: int = 0) -> list[Part]:
    reader, parts = Reader(computer.page, after_seq), []
    while True:
        part = await reader.part()
        assert part is not None
        parts.append(part)
        if part.checked_seq is not None:
            return parts


def marks(parts: list[Part]) -> list[str]:
    return [mark for part in parts for mark in MARK.findall(part.text)]


def long_messages(count: int, *, start: int = 1) -> list[Event]:
    """Messages at the longest a line quotes, each with a mark of its own."""
    return [person(seq, f"m-{seq} " + "x" * 5000) for seq in range(start, start + count)]


async def test_several_pages_and_parts_hold_every_event_once_in_order() -> None:
    computer = Computer(long_messages(450))
    parts = await every_part(computer)
    assert marks(parts) == [f"m-{seq}" for seq in range(1, 451)]
    assert len(parts) > 450 * 3000 / CHUNK_CHARS
    assert all(len(part.text) <= CHUNK_CHARS for part in parts)
    # A page was asked for once, from where the last one ended, though a part ended inside it.
    assert computer.asked == [0, 200, 400]


async def test_a_parts_cursor_is_its_last_events_and_only_the_last_part_ends_the_history() -> None:
    computer = Computer(long_messages(60), last_seq=64)
    parts = await every_part(computer)
    for part in parts:
        last = int(MARK.findall(part.text)[-1].removeprefix("m-"))
        assert part.through_seq == last
    assert [part.checked_seq for part in parts[:-1]] == [None] * (len(parts) - 1)
    # The numbers of events that are never stored count as read too.
    assert parts[-1].checked_seq == 64


async def test_a_part_is_as_long_as_one_call_takes() -> None:
    parts = await every_part(Computer(long_messages(60)))
    assert all(len(part.text) > CHUNK_CHARS - 3100 for part in parts[:-1])


async def test_reading_goes_on_behind_the_cursor() -> None:
    events = [person(seq, f"m-{seq}") for seq in range(1, 11)]
    computer = Computer(events)
    parts = await every_part(computer, after_seq=7)
    assert computer.asked == [7]
    assert marks(parts) == ["m-8", "m-9", "m-10"]


async def test_nothing_new_is_an_empty_part_at_the_end() -> None:
    computer = Computer([person(1, "m-1")], last_seq=5)
    assert await every_part(computer, after_seq=1) == [Part("", 1, 5)]


async def test_what_the_session_said_during_the_read_is_not_counted_as_read() -> None:
    computer = Computer([person(1, "m-1")])

    def talk(_: int) -> None:
        computer.events.append(person(2, "m-2"))
        computer.last_seq = 2

    computer.before = talk
    [part] = await every_part(computer)
    # The computer already had it, so it is in the summary; the gateway had only heard of the 1.
    assert marks([part]) == ["m-1", "m-2"]
    assert (part.through_seq, part.checked_seq) == (2, 1)


async def test_a_block_that_changed_replaces_the_version_that_waits() -> None:
    pending = {
        "seq": 2,
        "kind": "approval",
        "block_id": "b",
        "status": "pending",
        "title": "rm -rf build",
    }
    resolved = {**pending, "seq": 5, "first_seq": 2, "status": "resolved"}
    computer = Computer(
        [person(1, "m-1"), pending, reply(3, "m-3"), reply(4, "m-4"), resolved], size=3
    )

    def resolve(page: int) -> None:
        if page == 1:
            computer.events.remove(resolved)
        else:
            computer.events.append(resolved)

    computer.before = resolve
    [part] = await every_part(computer)
    assert "APPROVAL resolved: rm -rf build" in part.text
    assert "pending" not in part.text
    assert part.through_seq == 5


async def test_text_still_being_written_waits_for_its_last_version() -> None:
    writing = reply(2, "m-2 half", done=False)
    [part] = await every_part(Computer([person(1, "m-1"), writing]))
    assert marks([part]) == ["m-1"]
    assert part.through_seq == 2
    done = {**writing, "seq": 6, "first_seq": 2, "text": "m-2 whole", "done": True}
    [rest] = await every_part(Computer([person(1, "m-1"), done]), after_seq=part.through_seq)
    assert rest.text == "--- round 1 ---\nAGENT: m-2 whole"


async def test_thinking_and_subagents_say_nothing_and_are_read_over() -> None:
    events = [
        {"seq": 1, "kind": "thinking", "block_id": "a", "text": "secret " * 9000, "done": True},
        reply(2, "from a subagent", parent_block_id="t"),
        tool(3, "ls", parent_block_id="t"),
        {"seq": 4, "kind": "notice", "block_id": "n", "text": "compacted"},
    ]
    assert await every_part(Computer(events)) == [Part("", 4, 4)]


async def test_a_long_stretch_that_says_nothing_is_handed_out_as_it_goes() -> None:
    quiet = [{"seq": seq, "kind": "thinking", "block_id": f"b{seq}"} for seq in range(1, 60)]
    computer = Computer([*quiet, person(60, "m-60")], size=4)
    parts = await every_part(computer)
    assert parts[0] == Part("", 4 * PAGES_PER_CHUNK, None)
    assert marks(parts) == ["m-60"]


async def test_a_page_that_cannot_be_had_ends_the_read_after_what_was_read_before_it() -> None:
    computer = Computer([person(seq, f"m-{seq}") for seq in range(1, 9)], size=4)

    def fail(page: int) -> None:
        computer.broken = page > 1

    computer.before = fail
    reader = Reader(computer.page, 0)
    part = await reader.part()
    assert part is not None
    assert (marks([part]), part.through_seq, part.checked_seq) == (
        ["m-1", "m-2", "m-3", "m-4"],
        4,
        None,
    )
    assert await reader.part() is None


async def test_more_without_anything_new_is_no_page() -> None:
    async def stuck(after_seq: int) -> Page | None:
        return Page([person(1, "m-1")], True, 9)

    assert await Reader(stuck, 1).part() is None


@pytest.mark.parametrize("tools", [0, 40])
async def test_a_long_round_is_cut_between_events_whatever_its_lines_come_to(tools: int) -> None:
    """An agent's last word is given more room than those before it, so a shorter run of events
    can be the longer text. Nothing is lost by it."""
    events: list[Event] = [person(1, "m-1 " + "x" * 4000)]
    for seq in range(2, 700):
        text = f"m-{seq} " + "y" * 4000
        events.append(tool(seq, text) if tools and seq % 50 < 3 else reply(seq, text))
    parts = await every_part(Computer(events))
    replies = [f"m-{event['seq']}" for event in events if event["kind"] != "tool_call"]
    assert [mark for mark in marks(parts) if mark in set(replies)] == replies
    assert all(len(part.text) <= CHUNK_CHARS for part in parts)
