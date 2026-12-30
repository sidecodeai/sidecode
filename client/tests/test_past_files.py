"""A81: the pages of the sessions an agent keeps as files, whatever the agent."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from rc_client.agents import past_files
from rc_client.agents.base import Emit
from rc_client.agents.past import PastQuery, PastSession, moment, page_of, title_line
from rc_client.agents.past_files import SessionFile, SessionFiles, last_rows
from rc_client.agents.past_rows import HistoryRows
from rc_client.errors import RcError
from rc_client.tailing import FileTail
from tests.past_helpers import JUNE, written


def file(name: str, written_ns: int, size: int = 1) -> SessionFile:
    return SessionFile(written_ns, name, f"/files/{name}", size)


class Reader:
    """Describes a file by its name alone, and counts how often it had to."""

    def __init__(self, **sessions: PastSession | None) -> None:
        self.sessions = sessions
        self.read: list[str] = []
        self.files = SessionFiles(self._describe)

    def _describe(self, file: SessionFile) -> PastSession | None:
        self.read.append(file.name)
        found = PastSession(file.name, "/work", f"Title {file.name}", file.updated_at)
        return self.sessions.get(file.name, found)


def ids(sessions: list[PastSession]) -> list[str]:
    return [session.session_id for session in sessions]


def test_the_pages_go_from_the_newest_to_the_oldest_and_read_no_more_than_they_need() -> None:
    reader = Reader()
    files = [file("a", 100), file("c", 300), file("b", 200), file("d", 300)]

    first = reader.files.page(files, PastQuery(limit=2))
    assert ids(first.sessions) == ["d", "c"], "two of one moment go by their names"
    assert reader.read == ["d", "c"]

    second = reader.files.page(files, PastQuery(limit=2, after=first.next))
    assert ids(second.sessions) == ["b", "a"]
    assert second.next is None


def test_what_a_file_said_is_kept_until_it_is_written_to() -> None:
    reader = Reader()
    reader.files.page([file("a", 100), file("b", 200)], PastQuery(limit=5))
    reader.files.page([file("a", 100), file("b", 200)], PastQuery(limit=5))
    assert reader.read == ["b", "a"]
    reader.files.page([file("a", 100, size=2), file("b", 200)], PastQuery(limit=5))
    assert reader.read == ["b", "a", "a"]


def test_a_page_that_takes_too_long_is_short_and_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(past_files, "PAGE_TIME", 0.0)
    reader = Reader(c=None)
    files = [file("a", 100), file("b", 200), file("c", 300)]
    page = reader.files.page(files, PastQuery(limit=5))
    assert ids(page.sessions) == [] and page.next is not None
    assert reader.read == ["c"], "one file is always read, or a page would never move on"
    page = reader.files.page(files, PastQuery(limit=5, after=page.next))
    assert ids(page.sessions) == ["b"]


def test_a_session_in_two_files_is_given_once() -> None:
    twice = PastSession("a", "/work", "Newer", 2)
    reader = Reader(one=twice, two=replace(twice, title="Older"))
    page = reader.files.page([file("one", 200), file("two", 100)], PastQuery(limit=5))
    assert [session.title for session in page.sessions] == ["Newer"]


@pytest.mark.parametrize(
    ("words", "cwd", "found"),
    [
        (("auth",), None, True),
        (("auth", "windows"), None, True),
        (("auth", "linux"), None, False),
        (("gateway",), None, True),  # a word of the folder's path
        (("auth", "gateway"), None, True),  # one of each
        (("tête",), None, True),  # an accent written as one letter or as two
        ((), "/Users/me/dev/gateway", True),
        ((), "/Users/me/dev", False),  # the folder itself, not one above it
    ],
)
def test_what_a_request_asks_for(words: tuple[str, ...], cwd: str | None, found: bool) -> None:
    session = PastSession(
        "a", "/Users/me/dev/gateway", "Fix the AUTH test on Windows, te\u0302te", 1
    )
    query = PastQuery(limit=5, words=words, cwd=cwd)
    assert (query.pick(session) is not None) is found


def test_a_name_a_person_gave_is_the_title_that_is_shown_and_searched() -> None:
    session = PastSession("a", "/work", "What the agent called it", 1)
    query = PastQuery(limit=5, words=("mine",), names={"a": "Mine"})
    picked = query.pick(session)
    assert picked is not None and picked.title == "Mine" and picked.named


def test_a_page_of_what_is_in_memory_goes_on_where_it_stopped() -> None:
    sessions = [PastSession(name, "/work", name, at) for name, at in (("a", 1), ("b", 3), ("c", 3))]
    first = page_of(sessions, PastQuery(limit=1))
    assert ids(first.sessions) == ["c"]
    second = page_of(sessions, PastQuery(limit=2, after=first.next))
    assert ids(second.sessions) == ["b", "a"] and second.next is None


@pytest.mark.parametrize("after", ["x", [1], ["a", "b"], [1, 2], {"listed": None}])
def test_a_place_that_is_none_is_refused(after: object) -> None:
    with pytest.raises(RcError) as refused:
        Reader().files.page([file("a", 1)], PastQuery(limit=1, after=after))
    assert refused.value.code == "bad_request"


def test_a_title_is_one_line_of_at_most_200_characters() -> None:
    assert title_line("  Fix\n the   test ") == "Fix the test"
    assert len(title_line("x" * 500)) == 200


@pytest.mark.parametrize(
    ("value", "ms"),
    [
        ("2026-06-01T00:00:00.000Z", JUNE),
        ("2026-06-01T02:00:00+02:00", JUNE),
        (JUNE // 1000, JUNE),
        (JUNE, JUNE),
        ("soon", None),
        (None, None),
        (True, None),
        (0, None),
    ],
)
def test_the_time_a_record_carries(value: object, ms: int | None) -> None:
    assert moment(value) == ms


def test_the_last_rows_of_a_file_leave_the_mark_at_its_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = written(tmp_path / "s.jsonl", [{"n": n} for n in range(100)], JUNE)
    monkeypatch.setattr(past_files, "HISTORY_BYTES", 95)
    tail = FileTail(path=str(path))
    assert [row["n"] for row in last_rows(tail)] == [91, 92, 93, 94, 95, 96, 97, 98, 99]
    assert tail.offset == path.stat().st_size


# ----------------------------------------------------------- the stored rows


def call(status: str, **fields: object) -> Emit:
    return Emit("tool_call", {"block_id": "t1", "status": status, "started_at": 9, **fields})


def test_a_block_is_kept_once_where_it_first_stood_with_the_time_of_its_rows() -> None:
    rows = HistoryRows(before=1)
    rows.add([Emit("user_message", {"block_id": "u1", "text": "Go"})], 1000)
    rows.add([Emit("assistant_text", {"block_id": "a1", "delta": "Do"}, delta=True)], 1500)
    rows.add([call("running")], 2000)
    rows.add([Emit("assistant_text", {"block_id": "a1", "delta": "ne"}, delta=True)], 2500)
    # The text ends after the call that came in the middle of it, and stays before it.
    rows.add([Emit("assistant_text", {"block_id": "a1", "text": "Done", "done": True})], 3000)
    rows.add([call("succeeded", output="ok", ended_at=99, duration_ms=1)], 5000)
    rows.add([Emit("thinking", {"block_id": "h1", "delta": "Hm"}, delta=True)], 6000)

    events = rows.events()
    assert [event.kind for event in events] == ["user_message", "assistant_text", "tool_call"]
    assert [event.fields["ts"] for event in events] == [1000, 1500, 2000]
    assert events[1].fields["text"] == "Done" and "delta" not in events[1].fields
    finished = events[2].fields
    assert finished["status"] == "succeeded" and finished["output"] == "ok"
    assert (finished["started_at"], finished["ended_at"]) == (2000, 5000)
    assert finished["duration_ms"] == 3000


def test_a_call_nobody_saw_the_end_of_was_cut_off() -> None:
    rows = HistoryRows(before=1)
    rows.add([call("running")], 2000)
    assert rows.events()[0].fields["status"] == "cancelled"


def test_a_call_read_as_one_finished_row_keeps_the_length_its_agent_gave_it() -> None:
    rows = HistoryRows(before=1)
    rows.add([call("succeeded", ended_at=99, duration_ms=400)], 2000)
    fields = rows.events()[0].fields
    assert (fields["started_at"], fields["ended_at"], fields["duration_ms"]) == (1600, 2000, 400)


def test_only_what_history_shows_is_kept_and_the_last_list_of_tasks_alone() -> None:
    rows = HistoryRows(before=7)
    rows.add([Emit("session_title", {"title": "x"}), Emit("meta", {"model": "m"})], None)
    rows.add([Emit("todos", {"items": [1]}), Emit("todos", {"items": [2]})], None)
    rows.add([Emit("notice", {"level": "info", "text": "Compacted"})], None)
    events = rows.events()
    assert [event.kind for event in events] == ["notice", "todos"]
    assert events[1].fields["items"] == [2]
    assert {event.fields["ts"] for event in events} == {7}
