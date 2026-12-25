"""A74: what is kept on the disk, and that a deletion always has the last word."""

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
import stat
from pathlib import Path

import pytest

from rc_gateway.summaries.store import FORMAT, SummaryRow, SummaryStore
from rc_gateway.summaries.summary import Attention, Summary

SUMMARY = Summary("Where it stands", ("p",), ("c",), (Attention("waiting", "an answer"),))


def row(session_id: str = "s", *, username: str = "ada", device_id: str = "d") -> SummaryRow:
    return SummaryRow(session_id, username, device_id, 7, 9, SUMMARY, 1000, 2, 5000)


@pytest.fixture
def store(tmp_path: Path) -> SummaryStore:
    return SummaryStore(tmp_path / "summaries.sqlite3")


async def kept(store: SummaryStore) -> list[str]:
    return sorted(item.session_id for item in await store.load())


async def test_a_row_comes_back_as_it_was(store: SummaryStore) -> None:
    await store.write(row())
    await store.write(SummaryRow("empty", "ada", "d"))
    await store.close()
    stored = await SummaryStore(store.path).load()
    assert set(stored) == {row(), SummaryRow("empty", "ada", "d")}


async def test_a_newer_row_takes_the_older_ones_place(store: SummaryStore) -> None:
    await store.write(row())
    newer = SummaryRow("s", "ada", "d", 8, 9, None, 2000)
    await store.write(newer)
    assert await store.load() == (newer,)


async def test_only_the_gateways_own_user_can_read_the_file(store: SummaryStore) -> None:
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone() == ("wal",)


async def test_a_row_of_another_format_is_deleted_when_it_is_met(store: SummaryStore) -> None:
    await store.write(row("old"))
    await store.write(row("new"))
    with sqlite3.connect(store.path) as connection:
        connection.execute(
            "UPDATE session_summaries SET format=? WHERE session_id='old'", (FORMAT + 1,)
        )
    assert await kept(store) == ["new"]
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("SELECT count(*) FROM session_summaries").fetchone() == (1,)


async def test_a_summary_nobody_can_read_is_no_summary(store: SummaryStore) -> None:
    await store.write(row())
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE session_summaries SET summary='{'")
    [found] = await store.load()
    assert found.summary is None
    assert found.through_seq == 7


async def test_a_deletion_asked_for_after_a_write_has_the_last_word(store: SummaryStore) -> None:
    writing = asyncio.create_task(store.write(row()))
    await asyncio.sleep(0)
    store.discard("s")
    await writing
    assert await kept(store) == []


async def test_a_deletion_happens_though_whoever_asked_for_it_went_away(
    store: SummaryStore,
) -> None:
    await store.write(row())
    deleting = asyncio.create_task(store.forget_account("ada"))
    await asyncio.sleep(0)
    deleting.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await deleting
    assert await kept(store) == []


async def test_an_account_and_a_computer_take_their_own_and_nobody_elses(
    store: SummaryStore,
) -> None:
    await store.write(row("a1", username="ada", device_id="one"))
    await store.write(row("a2", username="ada", device_id="two"))
    await store.write(row("b1", username="bob", device_id="three"))
    await store.forget_device("two")
    assert await kept(store) == ["a1", "b1"]
    await store.forget_account("ada")
    assert await kept(store) == ["b1"]


async def test_clearing_deletes_all_and_says_how_many_there_were(store: SummaryStore) -> None:
    await store.write(row("a"))
    await store.write(row("b"))
    assert await store.clear() == 2
    assert await kept(store) == []


async def test_closing_lets_what_was_asked_for_reach_the_disk(store: SummaryStore) -> None:
    await store.write(row("a"))
    await store.write(row("b"))
    store.discard("a")
    await store.close()
    assert await kept(SummaryStore(store.path)) == ["b"]
