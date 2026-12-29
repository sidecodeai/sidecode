"""The line after an outage (A73): what was missed is fetched and read (A56), or the line goes."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from rc_gateway.hub import Hub

from ..catch_up_support import history_reply, history_request, refusal, subscribe, until
from ..conftest import (
    HubRig,
    device_hello,
    fake_app,
    fake_device,
    frames_of,
    hub_rig,
    session_summary,
)
from .events import START, Event, Timeline, asked
from .support import SAID, SESSION, hello, play, publish, settled, told


async def back(rig: HubRig, last_seq: int, **overrides: Any) -> None:
    """The device's link comes back, with the session as it is now."""
    rig.device = fake_device(rig.device_id)
    await rig.hub.attach_device(rig.device)
    summary = session_summary(SESSION, rig.device_id, last_seq=last_seq, **overrides)
    await rig.hub.handle_device_hello(rig.device, device_hello(sessions=[summary]))


@pytest.mark.asyncio
async def test_a_reconnect_with_nothing_missed_keeps_the_line(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path)
    say = Timeline()
    await publish(rig, state="running")
    await play(rig, say.started(), say.approval("r", "uv sync"))
    await back(rig, say.seq, state="needs_approval")
    assert (await hello(rig))["sessions"][0]["activity"]["text"] == "uv sync"
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_a_session_that_went_on_during_an_outage_loses_a_line_nobody_can_check(
    tmp_path: Path,
) -> None:
    """Nobody has it open, so nothing is fetched, and the approval may be long answered."""
    rig = await hub_rig(tmp_path)
    say = Timeline()
    await publish(rig, state="running")
    await play(rig, say.started(), say.approval("r", "uv sync"))
    rig.hub._buffers.clear()
    await settled()
    frames_of(rig.app)

    await back(rig, say.seq + 40, state="running")

    assert (await told(rig.app))[-1] is None
    assert "activity" not in (await hello(rig))["sessions"][0]
    # The next event is read as the first one: an agent at work, and not the old approval.
    await play(rig, Timeline(say.seq + 40).tool("b", "npm test"))
    assert (await hello(rig))["sessions"][0]["activity"]["text"] == "npm test"
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_the_events_of_an_outage_are_read_when_they_are_fetched(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path, fetch_timeout=5.0)
    say = Timeline()
    await publish(rig, state="running")
    await subscribe(rig, since=0, session_id=SESSION)
    await play(rig, say.started(), say.approval("r", "uv sync"))
    missed = [say.approval("r", "uv sync", status="resolved"), say.said(SAID), say.completed()]
    await settled()
    frames_of(rig.app)

    await back(rig, say.seq, state="idle")
    request = await history_request(rig.device)
    assert request is not None
    assert set(await told(rig.app)) == {"uv sync"}, "until they are here, it is the last known"
    # The latest event of each block, as `session.history` has it: the first two come again.
    old = Timeline()
    again = [old.started(), old.approval("r", "uv sync")]
    await rig.hub.handle_device_frame(rig.device, history_reply(request, [*again, *missed]))
    await until(lambda: SESSION not in rig.hub._catchups._holds)

    assert await told(rig.app) == [SAID]
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_events_that_could_not_be_fetched_take_the_line_away(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path, fetch_timeout=5.0)
    say = Timeline()
    await publish(rig, state="running")
    await subscribe(rig, since=0, session_id=SESSION)
    await play(rig, say.started(), say.approval("r", "uv sync"))
    await back(rig, say.seq + 5, state="running")
    request = await history_request(rig.device)
    assert request is not None
    # Sent while the fetch is out, it is held behind it and read after it.
    await play(rig, Timeline(say.seq + 5).tool("b", "npm test"))
    frames_of(rig.app)
    await rig.hub.handle_device_frame(rig.device, refusal(request))
    await until(lambda: SESSION not in rig.hub._catchups._holds)

    assert (await hello(rig))["sessions"][0]["activity"]["text"] == "npm test"
    await rig.hub.stop()


# ---- a turn that ended where nobody saw it ----


FIXED = "Fixed the build."


def finished(say: Timeline) -> list[Event]:
    return [say.tool("a", "make", status="succeeded"), say.said(FIXED), say.status("readonly")]


def failed(say: Timeline) -> list[Event]:
    return [
        say.tool("a", "make", status="failed"),
        say.error("Overloaded"),
        say.status("readonly"),
    ]


def finished_and_closed(say: Timeline) -> list[Event]:
    return [*finished(say), say.event("meta", control="none"), say.status("idle")]


def finished_and_asked_again(say: Timeline) -> list[Event]:
    return [*finished(say), asked(say), say.status("running")]


async def under_way(rig: HubRig, *events: Event, **summary: Any) -> None:
    """A turn up to the moment the link goes, in a session an app has open."""
    await publish(rig, state="running", **summary)
    await play(rig, *events)
    await subscribe(rig, since=events[-1]["seq"], session_id=SESSION)
    await settled()
    frames_of(rig.app)


async def watched(rig: HubRig, say: Timeline) -> None:
    """One the device only watches: it has no `turn_started` and no `turn_completed` (A7)."""
    begun = [asked(say), say.status("running"), say.tool("a", "make")]
    await under_way(rig, *begun, control="terminal")


async def restart(rig: HubRig, seen: int) -> None:
    """The gateway comes back with nothing in memory, and the app before the device."""
    await rig.hub.stop()
    rig.hub = Hub(rig.index, rig.devices, fetch_timeout=5.0)
    rig.app = fake_app()
    await rig.hub.attach_app(rig.app)
    await subscribe(rig, since=seen, session_id=SESSION)


async def fetched(rig: HubRig, missed: list[Event], *live: Event) -> None:
    """The device sends what history has of ``missed``, and ``live`` events while it is asked.

    History has no `status` and no `meta` (§6.4).
    """
    request = await history_request(rig.device)
    assert request is not None
    await play(rig, *live)
    events = [event for event in missed if event["kind"] not in ("status", "meta")]
    await rig.hub.handle_device_frame(rig.device, history_reply(request, events))
    await until(lambda: SESSION not in rig.hub._catchups._holds)


async def shown(rig: HubRig) -> tuple[str, str | None] | None:
    activity = (await hello(rig))["sessions"][0].get("activity")
    return None if activity is None else (activity["kind"], activity.get("text"))


either_way = pytest.mark.parametrize(
    "restarted", [False, True], ids=["link-lost", "gateway-restarted"]
)


@pytest.mark.asyncio
@either_way
@pytest.mark.parametrize(
    ("went_on", "summary", "line"),
    [
        (finished, {"state": "readonly"}, ("reply", FIXED)),
        (failed, {"state": "readonly"}, ("failed", "Overloaded")),
        (finished_and_closed, {"state": "idle", "control": "none"}, ("reply", FIXED)),
        (finished_and_asked_again, {"state": "running"}, ("think", None)),
    ],
    ids=["finished", "failed", "closed", "asked-again"],
)
async def test_a_watched_turn_that_ended_in_an_outage_shows_how_it_did(
    tmp_path: Path,
    restarted: bool,
    went_on: Callable[[Timeline], list[Event]],
    summary: dict[str, Any],
    line: tuple[str, str | None],
) -> None:
    rig = await hub_rig(tmp_path, fetch_timeout=5.0)
    say = Timeline()
    await watched(rig, say)
    seen = say.seq
    missed = went_on(say)
    if restarted:
        await restart(rig, seen)

    await back(rig, say.seq, **{"control": "terminal", **summary})
    await fetched(rig, missed)

    assert await shown(rig) == line
    await rig.hub.stop()


@pytest.mark.asyncio
@either_way
async def test_an_agent_that_was_lost_in_an_outage_has_failed(
    tmp_path: Path, restarted: bool
) -> None:
    """Its turn never ended, and the summary has it still."""
    rig = await hub_rig(tmp_path, fetch_timeout=5.0)
    say, turn = Timeline(), {"turn_id": "t", "started_at": START}
    await under_way(rig, say.started(), say.status("running"), say.tool("a", "make"), turn=turn)
    seen, gone = say.seq, "agent connection lost"
    missed = [say.error("the session ended unexpectedly"), say.status("error", detail=gone)]
    if restarted:
        await restart(rig, seen)

    await back(rig, say.seq, state="error", state_detail=gone, turn=turn)
    await fetched(rig, missed)

    assert await shown(rig) == ("failed", "the session ended unexpectedly")
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_an_end_that_is_all_an_outage_hid_is_found_as_well(tmp_path: Path) -> None:
    """The reply came before the link went, so the device has nothing to send."""
    rig = await hub_rig(tmp_path, fetch_timeout=5.0)
    say = Timeline()
    await watched(rig, say)
    await play(rig, say.tool("a", "make", status="succeeded"), say.said(FIXED))
    missed = [say.status("readonly")]
    await settled()
    assert await shown(rig) == ("think", None)
    frames_of(rig.app)

    await back(rig, say.seq, state="readonly", control="terminal")
    await fetched(rig, missed)

    assert (await told(rig.app))[-1] == FIXED, "the apps are told, and do not wait for a summary"
    assert await shown(rig) == ("reply", FIXED)
    await rig.hub.stop()


@pytest.mark.asyncio
async def test_what_the_hello_says_ends_no_turn_that_began_after_it(tmp_path: Path) -> None:
    rig = await hub_rig(tmp_path, fetch_timeout=5.0)
    say = Timeline()
    await watched(rig, say)
    missed = finished(say)
    await back(rig, say.seq, state="readonly", control="terminal")

    await fetched(rig, missed, asked(say), say.status("running"), say.tool("b", "npm test"))

    assert await shown(rig) == ("step", "npm test")
    await rig.hub.stop()
