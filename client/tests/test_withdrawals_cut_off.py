"""A session the device withdraws goes from the apps too, when the scan it runs in is cut off.

A terminal scan that goes on for too long is given up wherever it is. A withdrawal cut off after the
session was gone here and before the gateway heard of it left a row in every app that nothing would
ever remove, because the removal was only put on record once it had been said.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude import transcripts
from tests.test_session_start import Harness

GHOST = "ghost-1"


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Harness]:
    monkeypatch.setattr(transcripts, "find_transcript", lambda session_id: None)
    made = Harness(tmp_path)
    yield made
    made.close()


async def cut_off_at(
    harness: Harness, install: Callable[[Callable[..., Awaitable[None]]], None]
) -> None:
    """A sweep that is cancelled in the call `install` puts a stand-in in place of."""
    begun = asyncio.Event()

    async def never(*args: Any) -> None:
        begun.set()
        await asyncio.Event().wait()

    install(never)
    sweep = asyncio.create_task(harness.hub.sweep_ghosts())
    await asyncio.wait_for(begun.wait(), timeout=10)
    sweep.cancel()
    with pytest.raises(asyncio.CancelledError):
        await sweep


async def test_a_removal_cut_off_before_it_was_said_is_said_by_the_next_scan(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness.seed(GHOST)
    harness.hub.snapshot()  # the `hello` of the link that is up
    with monkeypatch.context() as patched:
        await cut_off_at(harness, lambda never: patched.setattr(harness.hub, "publish", never))
    assert harness.hub.entries == {}
    assert harness.removed() == []
    await harness.hub.sweep_ghosts()
    assert harness.removed() == [GHOST]
    await harness.hub.sweep_ghosts()
    assert harness.removed() == [GHOST], "said once on this link"


async def test_one_that_was_said_waits_for_the_next_link_as_before(harness: Harness) -> None:
    harness.seed(GHOST)
    harness.hub.snapshot()
    await harness.hub.sweep_ghosts()
    await harness.hub.sweep_ghosts()
    assert harness.removed() == [GHOST]
    harness.hub.snapshot()
    await harness.hub.sweep_ghosts()
    assert harness.removed() == [GHOST, GHOST]


async def test_one_the_link_had_no_room_for_is_said_on_the_next_pass_as_before(
    harness: Harness,
) -> None:
    harness.seed(GHOST)
    harness.hub.snapshot()
    harness.hub.link_room = lambda: 0
    await harness.hub.sweep_ghosts()
    harness.hub.link_room = lambda: 1000
    await harness.hub.sweep_ghosts()
    assert harness.removed() == [GHOST, GHOST]


async def test_a_session_whose_withdrawal_was_cut_off_before_it_went_is_not_called_gone(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It may have been used since: then it is a session like any other."""
    entry = harness.seed(GHOST)
    harness.hub.snapshot()
    with monkeypatch.context() as patched:
        await cut_off_at(harness, lambda never: patched.setattr(entry.channel, "close", never))
    assert harness.hub.entries == {GHOST: entry}
    monkeypatch.setattr(transcripts, "find_transcript", lambda session_id: Path("/t/one.jsonl"))
    await harness.hub.sweep_ghosts()
    harness.hub.snapshot()
    await harness.hub.sweep_ghosts()
    assert harness.removed() == []


async def test_one_that_is_withdrawn_after_all_goes_like_any_other(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = harness.seed(GHOST)
    harness.hub.snapshot()
    with monkeypatch.context() as patched:
        await cut_off_at(harness, lambda never: patched.setattr(entry.channel, "close", never))
    await harness.hub.sweep_ghosts()
    assert harness.hub.entries == {}
    assert GHOST in harness.removed()
