"""A client that is replaced while sessions work that no terminal is in (A86).

Codex on the shared app-server goes on without the client, and its service takes the session up in
the next one. An agent the client runs itself ends with it, and the messages that wait for it go on
by themselves, unless the stop cut a turn off.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

import pytest

from rc_client import attachments, uploads
from rc_client.errors import RcError
from rc_client.models import Session
from rc_client.sessions import carried
from rc_client.sessions import hub as hub_module
from rc_client.sessions.hub import SessionEntry
from tests.restart_helpers import TURN_KINDS, Machine, Run, until
from tests.test_hub import FakeRunner


class OwnProcess(FakeRunner):
    """An agent the client runs itself."""

    def __init__(self, run: Run, entry: SessionEntry, *, busy: bool = False) -> None:
        super().__init__(entry.channel)
        self._busy = busy
        self._next = partial(run.hub.schedule_drain, entry)

    async def finish(self) -> None:
        """Its turn ends, which is when it asks for the next message."""
        await super().finish()
        self._next()


class Elsewhere(OwnProcess):
    """One whose agent is a process of its own, which goes on without the client."""

    agent = "codex"
    private_process = False
    outlives_client = True

    def carried(self) -> dict[str, Any]:
        return {"thread": "t-1"}


def opened(run: Run, agent: str) -> SessionEntry:
    """A session that was opened from an app, with its agent there."""
    entry = run.hub.register_mirrored(
        Session(
            session_id="sess-1",
            device_id="dev-1",
            agent=agent,
            cwd="/repo",
            state="idle",
            origin="remote",
            control="remote",
            held=True,
        )
    )
    entry.runner = (Elsewhere if agent == "codex" else OwnProcess)(run, entry)
    return entry


async def send(run: Run, request_id: str, text: str, mode: str = "auto") -> dict[str, Any]:
    params = {"id": request_id, "session_id": "sess-1", "text": text, "mode": mode}
    said: dict[str, Any] = await run.hub.send(params)
    return said


async def at_work(run: Run, agent: str) -> SessionEntry:
    entry = opened(run, agent)
    await send(run, "m-1", "mend the tests")
    assert entry.session.state == "running"
    return entry


def taken_up(run: Run, *, busy: bool = True) -> Elsewhere:
    """The agent's service has found the session again: it has its runner, and nothing is left."""
    entry = run.entry()
    assert entry.carried is not None
    assert entry.carried.runner == {"thread": "t-1"} and 0 <= entry.carried.away < 5
    runner = Elsewhere(run, entry, busy=busy)
    entry.carried, entry.runner = None, runner
    return runner


def endings(run: Run) -> list[tuple[str, str]]:
    return [(each["turn_id"], each["stop_reason"]) for each in run.events("turn_completed")]


# ------------------------------------------------------ a service's own session


async def test_a_service_goes_on_with_the_turn_of_its_session(machine: Machine) -> None:
    first = await machine.client()
    await at_work(first, "codex")
    before = first.sessions()["sess-1"]
    await first.stop()
    assert endings(first) == []

    second = await machine.client()
    said = second.said["sess-1"]
    for same in ("state", "turn", "control", "queued"):
        assert said[same] == before[same], same
    await taken_up(second).finish()
    assert endings(second) == [(before["turn"]["turn_id"], "completed")]
    assert second.events("turn_started") == []


async def test_a_text_under_way_keeps_its_place(machine: Machine) -> None:
    """History has a text once it is whole, and an app sorts it by where it began."""
    first = await machine.client()
    channel = (await at_work(first, "codex")).channel
    await channel.emit_delta("assistant_text", "text-1", "One. ")
    await channel.flush_all()
    await channel.emit("user_message", block_id="m-2", text="and the docs", source="remote")
    (began,) = first.events("assistant_text")
    await first.stop()

    second = await machine.client()
    await second.stop()
    third = await machine.client()
    channel = third.entry().channel
    await channel.emit_delta("assistant_text", "text-1", "Two.")
    await channel.emit("assistant_text", block_id="text-1", text="One. Two.", done=True)
    told = [event["first_seq"] for event in third.events("assistant_text")]
    assert told == [began["first_seq"]] * 2
    assert third.entry().channel.begun == {}


async def test_the_messages_behind_its_turn_go_out_when_that_ends(machine: Machine) -> None:
    first = await machine.client()
    await at_work(first, "codex")
    await send(first, "m-2", "then the docs", mode="queue")
    await first.stop()

    second = await machine.client()
    runner = taken_up(second)
    await asyncio.sleep(0.05)
    assert runner.sent == [], "its turn is under way"
    await runner.finish()
    await until(lambda: runner.sent == ["then the docs"], "the message")


async def test_they_go_out_when_the_turn_had_ended_before_the_service_came(
    machine: Machine,
) -> None:
    first = await machine.client()
    await at_work(first, "codex")
    await send(first, "m-2", "then the docs", mode="queue")
    await first.stop()

    second = await machine.client()
    runner = taken_up(second, busy=False)
    await until(lambda: runner.sent == ["then the docs"], "the message")


async def test_a_session_its_service_does_not_have_any_more_ends_as_stopped(
    machine: Machine,
) -> None:
    """The app-server was replaced as well, for one: nobody can say how far the turn got."""
    first = await machine.client()
    entry = await at_work(first, "codex")
    card = {"block_id": "b-1", "request_id": "r-1", "tool": "shell", "title": "rm -rf build"}
    await entry.channel.emit("approval", **card, status="pending")
    await entry.channel.set_state("needs_approval")
    await send(first, "m-2", "then the docs", mode="queue")
    turn = first.sessions()["sess-1"]["turn"]
    await first.stop()

    second = await machine.client(service_wait=0.1)
    assert second.said["sess-1"]["state"] == "needs_approval"
    await until(lambda: second.entry().carried is None, "the end of the wait")
    await until(lambda: second.entry().session.state == "idle", "the end of the turn")
    assert endings(second) == [(turn["turn_id"], "stopped")]
    [asked], [expired] = first.events("approval"), second.events("approval")
    assert (asked["status"], expired["status"]) == ("pending", "expired")
    assert {name: expired[name] for name in card} == {name: asked[name] for name in card}
    assert [item["text"] for item in second.entry().queue] == ["then the docs"]


async def test_a_turn_from_long_ago_is_over(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody waits for a service then, and the first hello says so."""
    first = await machine.client()
    await at_work(first, "codex")
    turn = first.sessions()["sess-1"]["turn"]
    await first.stop()
    monkeypatch.setattr(carried, "FRESH_FOR", -1.0)

    second = await machine.client()
    said = second.said["sess-1"]
    assert (said["state"], said["turn"]) == ("idle", None)
    assert endings(second) == [(turn["turn_id"], "stopped")]
    assert second.entry().carried is None


REQUESTS: dict[str, tuple[Callable[[Run], Awaitable[Any]], Callable[[Elsewhere], bool]]] = {
    "stop": (
        lambda run: run.hub.stop({"session_id": "sess-1"}),
        lambda runner: runner.interrupts == 1,
    ),
    "approve": (
        lambda run: run.hub.approve(
            {"session_id": "sess-1", "request_id": "known", "option_id": "allow"}
        ),
        lambda runner: True,
    ),
    "answer": (
        lambda run: run.hub.answer({"session_id": "sess-1", "request_id": "known", "answers": {}}),
        lambda runner: True,
    ),
    "send": (
        lambda run: send(run, "m-9", "now", mode="interrupt"),
        lambda runner: runner.sent == ["now"],
    ),
    "close": (
        lambda run: run.hub.archive({"session_id": "sess-1", "archived": True}),
        lambda runner: runner.closed,
    ),
}


@pytest.mark.parametrize("name", REQUESTS)
async def test_a_request_waits_until_the_service_has_the_session(
    machine: Machine, name: str
) -> None:
    """An app shows the turn all the time, so it may ask something of it all the time."""
    first = await machine.client()
    await at_work(first, "codex")
    await first.stop()

    second = await machine.client()
    ask, arrived = REQUESTS[name]
    asking = asyncio.ensure_future(ask(second))
    await asyncio.sleep(0.05)
    assert not asking.done()
    runner = taken_up(second)
    await asyncio.wait_for(asking, timeout=5)
    assert arrived(runner)


async def test_a_request_is_refused_when_the_service_takes_too_long(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hub_module, "BRIDGE_WAIT", 0.05)
    first = await machine.client()
    await at_work(first, "codex")
    await first.stop()

    second = await machine.client()
    with pytest.raises(RcError) as refused:
        await second.hub.stop({"session_id": "sess-1"})
    assert refused.value.code == "timeout"
    assert second.entry().session.state == "running", "nothing of the session has changed"


async def test_a_request_that_waits_is_let_go_of_as_the_client_stops(machine: Machine) -> None:
    first = await machine.client()
    await at_work(first, "codex")
    await first.stop()

    second = await machine.client()
    asking = asyncio.ensure_future(second.hub.stop({"session_id": "sess-1"}))
    await asyncio.sleep(0.05)
    began = time.monotonic()
    await second.stop()
    with pytest.raises(RcError) as refused:
        await asking
    assert refused.value.code == "agent_unavailable"
    assert time.monotonic() - began < 1.0, "the stop waited for it"


async def test_what_one_client_s_service_had_no_time_for_the_next_one_gets(
    machine: Machine,
) -> None:
    first = await machine.client()
    await at_work(first, "codex")
    before = first.sessions()["sess-1"]
    await first.stop()
    await asyncio.sleep(0.1)
    second = await machine.client()
    await second.stop()
    assert second.events(*TURN_KINDS) == []

    await asyncio.sleep(0.1)
    third = await machine.client()
    assert third.said["sess-1"]["turn"] == before["turn"]
    left = third.entry().carried
    assert left is not None and left.away >= 0.2, "the time without a client is both"
    await taken_up(third).finish()
    assert endings(third) == [(before["turn"]["turn_id"], "completed")]


# ------------------------------------------------------ an agent of the client's


def agents_of(run: Run) -> list[OwnProcess]:
    """The agents this client starts from now on."""
    started: list[OwnProcess] = []

    async def build(entry: SessionEntry, *args: Any, **kwargs: Any) -> OwnProcess:
        started.append(OwnProcess(run, entry))
        return started[-1]

    run.hub._build_runner = build  # type: ignore[method-assign]
    return started


async def between_two_messages(run: Run) -> None:
    """A turn has ended, and the next message waits for the update, which is what stops here."""

    async def an_update(entry: SessionEntry) -> bool:
        return True

    entry = await at_work(run, "claude")
    await send(run, "m-2", "then the docs", mode="queue")
    await send(run, "m-3", "then the notes", mode="queue")
    run.hub.waits_for_update = an_update
    runner = entry.runner
    assert isinstance(runner, OwnProcess)
    await runner.finish()
    await asyncio.sleep(0.05)
    assert runner.sent == ["mend the tests"] and len(entry.queue) == 2


async def test_up_next_goes_on_by_itself_once_the_agent_can_start(machine: Machine) -> None:
    first = await machine.client()
    await between_two_messages(first)
    await first.stop()

    second = await machine.client()
    started = agents_of(second)
    assert second.said["sess-1"]["queued"] == 2
    await second.hub.clear_stale_queues()
    assert second.events("queue") == [], "the apps have it as it is"
    second.hub.carry_over.agent_started("codex")
    await asyncio.sleep(0.05)
    assert started == [], "its agent cannot start yet"

    second.hub.carry_over.agent_started("claude")
    await until(lambda: started and started[0].sent == ["then the docs"], "the first message")
    await started[0].finish()
    await until(lambda: started[0].sent == ["then the docs", "then the notes"], "the second")
    assert len(started) == 1
    assert second.events("queue")[-1]["pending"] == []


async def test_a_turn_the_stop_cut_off_leaves_its_messages_to_the_person(
    machine: Machine,
) -> None:
    """They may build on what it was doing, and only the person knows what that came to."""
    first = await machine.client()
    await at_work(first, "claude")
    await send(first, "m-2", "then the docs", mode="queue")
    await first.stop()

    second = await machine.client()
    started = agents_of(second)
    said = second.said["sess-1"]
    assert (said["state"], said["turn"], said["queued"]) == ("idle", None, 1)
    second.hub.carry_over.agent_started("claude")
    await asyncio.sleep(0.05)
    assert started == []
    assert [item["text"] for item in second.entry().queue] == ["then the docs"]
    await second.stop()
    assert await nothing_goes_out(machine, "then the docs"), "nor does another restart send them"


async def nothing_goes_out(machine: Machine, *waiting: str) -> bool:
    """Whether the next client leaves these messages where they are once the agents can start."""
    run = await machine.client()
    started = agents_of(run)
    run.hub.carry_over.agent_started("claude")
    await asyncio.sleep(0.05)
    return started == [] and [item["text"] for item in run.entry().queue] == list(waiting)


async def test_messages_from_long_ago_wait_for_the_person_too(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = await machine.client()
    await between_two_messages(first)
    await first.stop()
    with monkeypatch.context() as patch:
        patch.setattr(carried, "FRESH_FOR", -1.0)
        assert await nothing_goes_out(machine, "then the docs", "then the notes")
    await machine.runs[-1].stop()
    assert await nothing_goes_out(machine, "then the docs", "then the notes"), "nor later on"


async def test_a_turn_the_person_began_while_the_next_message_waited_is_cut_off_as_well(
    machine: Machine,
) -> None:
    """A message of theirs sends the one that was held back for an update, whose turn it is."""
    first = await machine.client()
    await between_two_messages(first)
    await send(first, "m-4", "and the changelog")
    assert first.entry().session.state == "running"
    await first.stop()
    assert await nothing_goes_out(machine, "then the notes", "and the changelog")


async def test_a_message_whose_turn_comes_as_the_client_stops_is_the_next_one_s(
    machine: Machine,
) -> None:
    """Sent by the client that stops, it would be a turn that is cut off as it begins."""
    first = await machine.client()
    entry = await at_work(first, "claude")
    await send(first, "m-2", "then the docs", mode="queue")
    runner = entry.runner
    assert isinstance(runner, OwnProcess)
    await runner.finish()
    await first.stop()
    assert runner.sent == ["mend the tests"]

    second = await machine.client()
    await second.stop()
    third = await machine.client()
    started = agents_of(third)
    third.hub.carry_over.agent_started("claude")
    await until(lambda: started and started[0].sent == ["then the docs"], "the message")


async def test_the_files_of_a_waiting_message_stay_on_disk_over_the_stop(
    machine: Machine,
) -> None:
    """One came ahead of its message, and one is written already for whoever takes it (A49, A78)."""
    first = await machine.client()
    entry = await at_work(first, "claude")
    sent = uploads.root() / ("a" * 32)
    written = attachments.state_root() / "sess-1" / "m-2" / "notes.txt"
    for path in (sent, written):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("the notes", encoding="utf-8")
    await send(first, "m-2", "see this", mode="queue")
    named = [{"name": "clip.mp4", "mime": "video/mp4", "upload_id": sent.name}]
    notes = attachments.Attachment("notes.txt", "text/plain", 9, str(written))
    [item] = entry.queue
    item |= {"attachments": named, "written": [notes]}
    await first.stop()
    assert sent.exists() and written.exists()

    second = await machine.client()
    [item] = second.entry().queue
    assert item["attachments"] == named and item["written"] == [notes]


async def test_a_client_that_is_killed_says_that_up_next_is_empty(machine: Machine) -> None:
    """Nobody wrote the messages down, and the gateway still lists them."""
    first = await machine.client()
    await at_work(first, "claude")
    await send(first, "m-2", "then the docs", mode="queue")
    await first.die()

    second = await machine.client()
    assert second.said["sess-1"]["queued"] == 0
    await second.hub.clear_stale_queues()
    assert [each["pending"] for each in second.events("queue")] == [[]]
