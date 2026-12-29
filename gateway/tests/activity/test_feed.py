"""How the lines reach an account's apps: at what pace, over which frames, and what ends one."""

from __future__ import annotations

import logging
import tracemalloc
from collections.abc import Iterator
from typing import Any

import pytest

from rc_gateway.activity import table
from rc_gateway.activity.feed import MAX_ID_CHARS, PACE_SECONDS, SETTLE_SECONDS, ActivityFeed
from rc_gateway.activity.table import ActivityTable

from ..conftest import VirtualClock, session_summary
from .events import Event, Timeline

SESSION = "ac710000-2222-4333-8444-555555555555"
OTHER = "ac720000-2222-4333-8444-555555555555"
DEVICE = "c5efb1ec-2912-4619-90f7-93b5172fd712"
OTHER_DEVICE = "d6f0c2fd-3a23-472a-a108-a4c6283fe823"
FORGED = {"kind": "reply", "text": "forged", "at": 1}


class Rig:
    """A feed on a clock the test moves, and every frame it had broadcast, as an app gets it."""

    def __init__(self, **options: Any) -> None:
        self.clock = VirtualClock()
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self.feed = ActivityFeed(
            self.broadcast, clock=lambda: self.clock.now, sleep=self.clock.sleep, **options
        )

    async def broadcast(self, username: str, frame: dict[str, Any]) -> None:
        self.sent.append((username, self.feed.laid_over(username, frame)))

    def play(
        self, *events: Event, session: str = SESSION, owner: str = "ada", device: str = DEVICE
    ) -> None:
        for event in events:
            self.feed.on_event(owner, device, session, event)

    async def told(self, seconds: float = 0.0) -> list[str | None]:
        """What was sent while ``seconds`` went by: each line's text, else its kind."""
        del self.sent[:]
        await self.clock.advance(seconds)
        return [_words(frame["activity"]) for _, frame in self.sent]

    def line(self, session: str = SESSION, owner: str = "ada", device: str = DEVICE) -> Any:
        shown = self.feed.with_activity(owner, session_summary(session, device))
        return _words(shown.get("activity"))


def _words(activity: dict[str, Any] | None) -> str | None:
    if activity is None:
        return None
    words = activity.get("text") or activity["kind"]
    assert isinstance(words, str)
    return words


@pytest.fixture
def rig() -> Iterator[Rig]:
    made = Rig()
    yield made
    made.feed.stop()


def summary(session: str = SESSION, **overrides: Any) -> dict[str, Any]:
    return session_summary(session, DEVICE, **overrides)


# ---- the frame, and when it goes out ----


@pytest.mark.asyncio
async def test_a_change_is_a_small_frame_to_the_owner(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.approval("r", "uv sync"))
    await rig.told()
    assert rig.sent == [
        (
            "ada",
            {
                "type": "session.activity",
                "device_id": DEVICE,
                "session_id": SESSION,
                "activity": {
                    "kind": "ask",
                    "tool_kind": "shell",
                    "text": "uv sync",
                    "at": say.now,
                },
            },
        )
    ]


@pytest.mark.asyncio
async def test_an_ask_and_each_way_a_turn_ends_go_out_at_once(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.question("q", "Which clock?"))
    assert await rig.told() == ["Which clock?"]
    rig.play(say.question("q", "Which clock?", status="resolved"), say.said("Done."))
    rig.play(say.completed())
    assert await rig.told() == ["Done."]
    rig.play(say.started(), say.error("It broke."), say.completed("error"))
    assert await rig.told() == ["It broke."]
    rig.play(say.started(), say.completed("error", limit={"resets_at": None}))
    assert await rig.told() == ["limit"]
    rig.play(say.started(), say.completed())
    assert await rig.told() == [None]


@pytest.mark.asyncio
async def test_steps_go_out_a_pace_apart_and_the_last_always_does(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started())
    assert await rig.told(SETTLE_SECONDS) == ["think"]
    told: list[str | None] = []
    for number in range(30):
        rig.play(say.tool(f"t{number}", f"step {number}"))
        told += await rig.told(0.1)
    told += await rig.told(PACE_SECONDS)
    told += await rig.told(PACE_SECONDS)
    assert len(told) == 2, "three seconds of steps after the first frame are two more frames"
    assert told[-1] == "step 29"
    assert await rig.told(60) == []


@pytest.mark.asyncio
async def test_a_call_that_follows_another_within_moments_is_told_once(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.tool("a", "one"))
    rig.play(say.tool("a", "one", status="succeeded"), say.tool("b", "two"))
    assert await rig.told(SETTLE_SECONDS) == ["two"]


@pytest.mark.asyncio
async def test_what_goes_out_at_once_does_not_wait_for_a_step_and_is_not_said_again(
    rig: Rig,
) -> None:
    say = Timeline()
    rig.play(say.started())
    await rig.told(SETTLE_SECONDS)
    rig.play(say.tool("a", "make"))
    assert await rig.told(0.5) == []
    rig.play(say.approval("r", "make"))
    assert await rig.told(0.1) == ["make"]
    assert await rig.told(60) == []


@pytest.mark.asyncio
async def test_a_step_after_an_answer_keeps_the_pace_of_the_steps(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.tool("a", "make"))
    assert await rig.told(SETTLE_SECONDS) == ["make"]
    rig.play(say.approval("r", "rm -r build"))
    assert await rig.told() == ["rm -r build"]
    rig.play(say.approval("r", "rm -r build", status="resolved"))
    assert await rig.told(1.0) == []
    assert await rig.told(1.0) == ["make"]


@pytest.mark.asyncio
async def test_a_line_that_came_back_to_what_was_sent_last_is_sent_again(rig: Rig) -> None:
    """Another frame may have shown an app the line in between, so nobody may guess here."""
    say = Timeline()
    rig.play(say.started(), say.tool("a", "one"))
    assert await rig.told(SETTLE_SECONDS) == ["one"]
    rig.play(say.tool("b", "two"))
    assert rig.line() == "two", "a summary sent now shows the second call"
    rig.play(say.tool("b", "two", status="succeeded"))
    assert await rig.told(PACE_SECONDS) == ["one"]


@pytest.mark.asyncio
async def test_each_session_keeps_its_own_pace(rig: Rig) -> None:
    first, second = Timeline(), Timeline()
    rig.play(first.started(), first.tool("a", "one"))
    rig.play(second.started(), second.tool("a", "two"), session=OTHER)
    assert sorted(map(str, await rig.told(SETTLE_SECONDS))) == ["one", "two"]


@pytest.mark.asyncio
async def test_a_broadcast_that_fails_costs_one_frame_and_nothing_said_reaches_the_log(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig()
    rig.play((say := Timeline()).started())
    working = rig.feed._broadcast

    async def broken(username: str, frame: dict[str, Any]) -> None:
        raise RuntimeError("no way out")

    monkeypatch.setattr(rig.feed, "_broadcast", broken)
    with caplog.at_level(logging.DEBUG):
        rig.play(say.tool("a", "a very private step"))
        await rig.told(SETTLE_SECONDS)
    assert "session activity could not be sent" in caplog.text
    assert "private" not in caplog.text
    monkeypatch.setattr(rig.feed, "_broadcast", working)
    rig.play(say.tool("b", "the next step"))
    assert await rig.told(PACE_SECONDS) == ["the next step"]
    rig.feed.stop()


@pytest.mark.asyncio
async def test_nothing_goes_out_after_the_feed_is_stopped(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started())
    await rig.told()
    rig.feed.stop()
    assert await rig.told(60) == []
    assert rig.line() is None


# ---- the frames that carry a session ----


@pytest.mark.asyncio
async def test_every_frame_that_carries_a_session_carries_its_line_now(rig: Rig) -> None:
    say = Timeline()
    updated = {"type": "session.updated", "session": summary()}
    reply = {"type": "reply", "id": "1", "ok": True, "result": {"session": summary(), "n": 1}}
    small = {"type": "session.activity", "device_id": DEVICE, "session_id": SESSION}
    rig.play(say.started(), say.said("Done."), say.completed())
    line = {"kind": "reply", "text": "Done.", "at": say.now}
    assert rig.feed.laid_over("ada", updated)["session"] == {**summary(), "activity": line}
    assert rig.feed.laid_over("ada", reply) == {
        **reply,
        "result": {"session": {**summary(), "activity": line}, "n": 1},
    }
    assert rig.feed.laid_over("ada", small) == {**small, "activity": line}
    assert rig.feed.with_activities("ada", [summary(), summary(OTHER)]) == [
        {**summary(), "activity": line},
        summary(OTHER),
    ]
    assert "activity" not in updated["session"], "the frame is another socket's too"


@pytest.mark.parametrize(
    "frame",
    [
        {"type": "session.event", "session_id": SESSION, "event": {"kind": "meta"}},
        {"type": "session.updated"},
        {"type": "session.updated", "session": "x"},
        {"type": "reply", "id": "1", "ok": True, "result": None},
        {"type": "reply", "id": "1", "ok": True, "result": {"session": None}},
        {"type": "reply", "id": "1", "ok": False, "error": {"code": "not_found"}},
    ],
)
def test_a_frame_without_a_session_passes_as_it_is(frame: dict[str, Any]) -> None:
    assert Rig().feed.laid_over("ada", frame) == frame


@pytest.mark.asyncio
async def test_what_stands_under_the_name_already_is_never_passed_on(rig: Rig) -> None:
    forged = {**summary(), "activity": FORGED}
    updated = {"type": "session.updated", "session": forged}
    reply = {"type": "reply", "id": "1", "ok": True, "result": {"session": forged}}
    assert rig.feed.laid_over("ada", updated)["session"] == summary()
    assert rig.feed.laid_over("ada", reply)["result"]["session"] == summary()
    assert rig.feed.with_activity("ada", forged) == summary()
    say = Timeline()
    rig.play(say.started(), say.said("Real."), say.completed())
    assert rig.feed.laid_over("ada", updated)["session"]["activity"]["text"] == "Real."


# ---- whose line it is ----


@pytest.mark.asyncio
async def test_no_other_account_and_no_other_device_is_shown_a_line(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.said("Ada's."), say.completed())
    assert rig.line() == "Ada's."
    assert rig.line(owner="eve") is None
    assert rig.line(device=OTHER_DEVICE) is None
    small = {"type": "session.activity", "device_id": DEVICE, "session_id": SESSION}
    assert rig.feed.laid_over("eve", small)["activity"] is None
    await rig.told()
    assert {owner for owner, _ in rig.sent} <= {"ada"}


@pytest.mark.asyncio
async def test_an_event_nobody_owns_is_not_read(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.said("Whose?"), say.completed(), owner="")
    assert rig.line() is None
    assert await rig.told(60) == []


@pytest.mark.asyncio
async def test_a_session_with_an_id_no_device_gives_is_not_read(rig: Rig) -> None:
    rig.play(Timeline().started(), session="x" * 5000)
    assert rig.line("x" * 5000) is None


@pytest.mark.asyncio
async def test_a_session_that_moved_to_another_device_starts_afresh(rig: Rig) -> None:
    rig.play((say := Timeline()).started(), say.said("Before."), say.completed())
    rig.play(Timeline().started(), device=OTHER_DEVICE)
    assert rig.line() is None
    assert rig.line(device=OTHER_DEVICE) == "think"


@pytest.mark.asyncio
async def test_an_account_that_fills_its_room_takes_none_of_anothers() -> None:
    rig = Rig(table=ActivityTable(per_account=3, in_all=100))
    done = [(say := Timeline()).started(), say.said("Done."), say.completed()]
    rig.play(*done, session="b", owner="bea")
    for number in range(50):
        rig.play(*done, session=f"a{number}", owner="ada")
    assert rig.line("b", owner="bea") == "Done."
    kept = [number for number in range(50) if rig.line(f"a{number}") == "Done."]
    assert kept == [47, 48, 49]
    rig.feed.stop()


@pytest.mark.asyncio
async def test_the_session_that_was_quiet_longest_makes_room() -> None:
    rig = Rig(table=ActivityTable(per_account=2, in_all=3))
    lines = {name: Timeline() for name in ("a", "b", "c", "d", "e")}
    rig.play(lines["a"].started(), session="a")
    rig.play(lines["b"].started(), session="b")
    rig.play(lines["a"].tool("t", "again"), session="a")
    rig.play(lines["c"].started(), session="c")
    assert [rig.line(name) for name in "abc"] == ["again", None, "think"]
    # The limit on the whole table, once an account has room and the gateway has none.
    rig.play(lines["d"].started(), session="d", owner="bea")
    rig.play(lines["e"].started(), session="e", owner="cyd")
    assert rig.line("a") is None
    assert rig.line("c") == "think"
    assert rig.line("d", owner="bea") == "think"
    assert rig.line("e", owner="cyd") == "think"
    rig.feed.stop()


def test_the_room_is_what_the_protocol_states() -> None:
    assert table.MAX_SESSIONS_PER_ACCOUNT == 256
    assert table.MAX_SESSIONS == 16_384


@pytest.mark.asyncio
async def test_a_full_table_fits_beside_the_rest_whatever_devices_send() -> None:
    """The container has 512 MiB. An event may hold 64 KB, and a device decides of what."""
    sessions, long = 64, "\U0001f600" * 3_000
    rig = Rig()
    tracemalloc.start()
    try:
        for number in range(sessions):
            name = f"{number:03d}{long}"[:MAX_ID_CHARS]
            rig.play(*_as_much_as_it_can(long), session=name)
        # What goes out at once is out, and what waits for its time waits.
        await rig.told()
        rig.sent.clear()
        held, _ = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert rig.line(name) is not None
    assert held / sessions * table.MAX_SESSIONS < 200 * 2**20
    rig.feed.stop()


def _as_much_as_it_can(long: str) -> Iterator[Event]:
    """A turn that failed, and one that runs with more under way and more said than fits a line."""
    say = Timeline()
    yield from (say.started(), say.error(long), say.completed("error"), say.started())
    yield from (say.said(long), say.error(long))
    for number in range(40):
        yield say.tool(f"{number}{long}", f"{number}{long}")
    for number in range(40):
        yield say.approval(f"{number}{long}", f"{number}{long}")
        yield say.question(f"{number}{long}", f"{number}{long}")


# ---- what ends a line, and what does not ----


@pytest.mark.asyncio
async def test_an_archived_session_has_no_line_and_gets_none_from_its_last_words(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.tool("a", "make"))
    rig.feed.on_summary(summary(archived=True, last_seq=say.seq))
    rig.play(say.said("Stopping."), say.completed("interrupted"), say.status("stopped"))
    assert await rig.told(60) == [], "the summary that says archived tells the apps"
    assert rig.line() is None
    shown = {"type": "session.updated", "session": summary(archived=True)}
    assert "activity" not in rig.feed.laid_over("ada", shown)["session"]


@pytest.mark.asyncio
async def test_a_session_back_from_the_archive_is_read_again(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.said("Before."), say.completed())
    rig.feed.on_summary(summary(archived=True, last_seq=say.seq))
    rig.feed.on_summary(summary(last_seq=say.seq))
    assert rig.line() is None
    rig.play(say.started())
    assert rig.line() == "think"


@pytest.mark.asyncio
async def test_a_summary_at_rest_ends_a_turn_whose_end_never_came(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.said("As far as I got."), say.tool("a", "make"))
    rig.feed.on_summary(summary(state="idle", turn={"turn_id": "t"}, last_seq=say.seq))
    assert rig.line() == "make", "a turn is under way, whatever the state has not caught up with"
    rig.feed.on_summary(summary(state="running", last_seq=say.seq))
    assert rig.line() == "make"
    rig.feed.on_summary(summary(state="idle", last_seq=say.seq))
    assert await rig.told() == ["As far as I got."]


@pytest.mark.asyncio
@pytest.mark.parametrize("beside", [-1, 5])
async def test_a_summary_that_is_not_level_with_the_events_ends_nothing(
    rig: Rig, beside: int
) -> None:
    say = Timeline()
    rig.play(say.started(), say.said("As far as I got."), say.tool("a", "make"))
    rig.feed.on_summary(summary(state="idle", last_seq=say.seq + beside))
    assert rig.line() == "make"


@pytest.mark.asyncio
async def test_a_session_that_went_on_without_the_gateway_is_forgotten(rig: Rig) -> None:
    say, other = Timeline(), Timeline()
    rig.play(say.started(), say.tool("a", "make"))
    rig.play(other.started(), other.tool("a", "ls"), session=OTHER)
    await rig.told(SETTLE_SECONDS)
    hello = [summary(last_seq=say.seq + 9), summary(OTHER, last_seq=other.seq)]
    rig.feed.on_device_hello(hello, fetching=lambda session_id: False)
    assert rig.line() is None
    assert rig.line(OTHER) == "ls", "it did nothing meanwhile"
    assert await rig.told() == [None]
    # What it does next is read from there on, and an event from before the gap is still old.
    rig.play(Timeline(1).tool("a", "make"))
    assert rig.line() is None
    rig.play(Timeline(say.seq + 9).tool("b", "npm test"))
    assert rig.line() == "npm test"


@pytest.mark.asyncio
async def test_a_session_whose_events_are_being_fetched_is_read_on(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.tool("a", "make"))
    rig.feed.on_device_hello([summary(last_seq=say.seq + 9)], fetching=lambda session_id: True)
    assert rig.line() == "make"
    rig.play(say.tool("a", "make", status="succeeded"), say.said("Built."), say.completed())
    assert rig.line() == "Built."


@pytest.mark.asyncio
async def test_what_was_fetched_is_closed_by_the_state_the_hello_gave(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.status("running"), say.said("Built."))
    say.status("readonly")
    rig.feed.on_caught_up(summary(state="readonly", last_seq=say.seq))
    assert await rig.told() == ["Built."]
    rig.feed.on_caught_up(summary(state="readonly", last_seq=say.seq))
    assert await rig.told(60) == [], "it was said"
    rig.feed.on_caught_up(summary(OTHER, state="running", last_seq=4))
    assert rig.line(OTHER) is None, "nothing was read of it"
    rig.feed.on_caught_up(summary(state="stopped", archived=True, last_seq=say.seq + 1))
    assert rig.line() is None


@pytest.mark.asyncio
async def test_events_that_will_not_come_take_the_line_away_once(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.said("Done."), say.completed())
    await rig.told()
    rig.feed.forget_missed(SESSION, say.seq)
    assert rig.line() == "Done.", "an app was behind, and the gateway was not"
    rig.feed.forget_missed(SESSION, say.seq + 1)
    rig.feed.forget_missed(SESSION, say.seq + 1)
    rig.feed.forget_missed(OTHER, 9)
    assert await rig.told(60) == [None]


@pytest.mark.asyncio
async def test_a_removed_session_has_no_line_and_no_frame_of_its_own(rig: Rig) -> None:
    say = Timeline()
    rig.play(say.started(), say.said("Done."), say.completed())
    rig.feed.drop(SESSION)
    rig.feed.drop(SESSION)
    assert rig.line() is None
    assert await rig.told(60) == []
