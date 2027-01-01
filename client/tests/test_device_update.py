"""The moment an update waits for on a computer that always has work (amendment A86, 7.4).

`test_daemon.py` has what holds an update back. Here is what follows such a refusal: the client says
`update.ready` once nothing holds the update back any more, keeps that moment for the request that
comes, and starts nothing new from an accepted update to the restart.

The first part drives `DeviceUpdate` with a real hub and a small fake for the agent. What takes
`LONG` there ends only where a test ends it, and the half minute between two words goes by on a
clock the test moves. The second part is the whole daemon on a fake gateway.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any, cast

import pytest

from rc_client import device_update, gateway
from rc_client.build import write_build
from rc_client.daemon import Daemon
from rc_client.device_update import DeviceUpdate
from rc_client.errors import RcError
from rc_client.registry import Registry
from rc_client.sessions.command_lines import CommandLine
from rc_client.sessions.hub import SessionHub
from rc_client.sessions.resume import RESUME_PROMPT, ResumeScheduler
from rc_client.terminal import TerminalManager
from tests import limit_helpers
from tests.helpers import device_frame_validator, drain, load_fixture, tick
from tests.limit_helpers import until
from tests.test_daemon import (
    RUNNING_BUILD,
    SERVED_BUILD,
    FakeTerminal,
    be_running,
    driven_session,
    hold_a_message,
    recorded_build,
    request,
    running_daemon,
    update_request,
)
from tests.test_gateway_link import FakeGateway
from tests.test_hub import FakeRunner, add_session
from tests.test_shared_control import FakeAttachment, agents

__all__ = ["recorded_build", "running_daemon"]

OTHER_BUILD = "c" * 64
QUICK = 0.01
LONG = 60.0
MINUTE_MS = 60_000
NOW_MS = 1_788_948_000_000

# The requests that 7.4 refuses while an update installs, and its words for it.
STARTS_WORK = (
    "session.create",
    "session.send",
    "session.command",
    "session.takeover",
    "terminal.open",
)
UPDATING = {
    "code": "agent_unavailable",
    "message": "this device is updating; try again in a moment",
}


def from_the_gateway(build: str = SERVED_BUILD) -> dict[str, Any]:
    """The gateway's own request: if you are in use, tell me when you are not."""
    return {"build": build, "notify": True}


def from_an_app(build: str = SERVED_BUILD) -> dict[str, Any]:
    return {"build": build}


class Clock:
    """The monotonic clock the update reads, moved by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


class Updater:
    """Stands in for the detached `rc-client self-update`, which ends when a test says so."""

    def __init__(self) -> None:
        self.builds: list[str] = []
        self.code = 0
        self._ended = asyncio.Event()

    async def spawn(self, build: str) -> Updater:
        self.builds.append(build)
        return self

    async def wait(self) -> int:
        await self._ended.wait()
        return self.code

    def end(self, code: int) -> None:
        self.code = code
        self._ended.set()


class Device:
    """A client with one session it runs the agent of itself, and the gateway that hears it."""

    def __init__(self, tmp_path: Path) -> None:
        self.frames: list[dict[str, Any]] = []
        # Whether `update.ready` is answered with a new request at once, as the gateway does.
        self.asked_at_once = False
        self._asked: asyncio.Task[dict[str, Any]] | None = None
        self.registry = Registry(tmp_path / "state.sqlite3")
        self.hub = SessionHub(self.registry, self._publish, "dev-1", agents)
        self.terminals = TerminalManager(self._publish)
        self.updates = DeviceUpdate(self.hub, self.terminals, self._publish)
        self.hub.waits_for_update = self.updates.holds
        self.entry = add_session(self.hub)

    async def _publish(self, frame: dict[str, Any]) -> None:
        self.frames.append(frame)
        if frame["type"] == "update.ready" and self.asked_at_once:
            self._asked = asyncio.create_task(self.updates.request(from_the_gateway()))

    def said(self) -> list[str]:
        """The build each `update.ready` named, in order."""
        return [frame["build"] for frame in self.frames if frame["type"] == "update.ready"]

    def failures(self) -> list[str]:
        return [frame["message"] for frame in self.frames if frame["type"] == "update.failed"]

    @property
    def agent(self) -> FakeRunner:
        assert isinstance(self.entry.runner, FakeRunner)
        return self.entry.runner

    def waiting(self) -> list[str]:
        return [item["text"] for item in self.entry.queue]

    async def send(self, text: str, mode: str = "auto") -> None:
        await self.hub.send({"id": text, "session_id": "sess-1", "text": text, "mode": mode})

    async def turn_ends(self) -> None:
        """The agent is through with its turn, and its runner asks for the next message."""
        await self.agent.finish()
        await drain(self.hub, self.entry)

    async def refuses(self, params: dict[str, Any]) -> str:
        """Why an update is refused now."""
        with pytest.raises(RcError) as refusal:
            await self.updates.request(params)
        assert refusal.value.code == "conflict"
        return refusal.value.message

    async def offers(self, taken: bool = False) -> None:
        """Say `update.ready`, for an update that had to wait for a terminal."""
        self.asked_at_once = taken
        async with a_terminal(self):
            await self.refuses(from_the_gateway())
        await until(lambda: self.said() != [] and self.updates.installing is taken)

    async def takes(self) -> None:
        """Take the update between two queued messages, and wait for its updater."""
        self.asked_at_once = True
        await self.send("first")
        await self.send("second", mode="queue")
        await self.refuses(from_the_gateway())
        await self.turn_ends()
        await until(lambda: self.updates.installing)


@asynccontextmanager
async def a_turn(device: Device) -> AsyncIterator[None]:
    await device.send("first")
    yield
    await device.agent.finish()


@asynccontextmanager
async def a_terminal(device: Device) -> AsyncIterator[None]:
    device.terminals._terminals["term-1"] = cast(Any, FakeTerminal())
    yield
    del device.terminals._terminals["term-1"]


@asynccontextmanager
async def a_request(device: Device) -> AsyncIterator[None]:
    """A request that starts work, on its way; it fails in the end, and is over all the same."""
    arrived, answer = asyncio.Event(), asyncio.Event()

    async def handler(frame: dict[str, Any]) -> dict[str, Any]:
        arrived.set()
        await answer.wait()
        raise RcError("not_found", "unknown session")

    served = asyncio.ensure_future(device.updates.starting(handler)({}))
    await arrived.wait()
    yield
    answer.set()
    with pytest.raises(RcError):
        await served


async def several_looks() -> None:
    """Time enough for the client to look for the moment a few times over."""
    await asyncio.sleep(10 * QUICK)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    hand = Clock()
    monkeypatch.setattr(device_update, "time", hand)
    return hand


@pytest.fixture
def updater(monkeypatch: pytest.MonkeyPatch) -> Updater:
    stand_in = Updater()
    monkeypatch.setattr(device_update, "spawn_self_update", stand_in.spawn)
    return stand_in


@pytest.fixture
async def device(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded_build: str,
    clock: Clock,
    updater: Updater,
) -> AsyncIterator[Device]:
    monkeypatch.setattr(device_update, "LOOK_EVERY", QUICK)
    monkeypatch.setattr(device_update, "KEPT_FOR", LONG)
    monkeypatch.setattr(device_update, "RESTART_WAIT", LONG)
    built = Device(tmp_path)
    yield built
    await built.updates.stop()
    built.registry.close()


# ------------------------------------------------------------ `update.ready`

Occupied = Callable[[Device], AbstractAsyncContextManager[None]]


@pytest.mark.parametrize("occupied", [a_turn, a_terminal, a_request])
async def test_the_gateway_is_told_once_when_nothing_holds_its_update_back_any_more(
    device: Device, occupied: Occupied
) -> None:
    async with occupied(device):
        await device.refuses(from_the_gateway())
        await several_looks()
        assert device.said() == []

    await until(lambda: device.said() != [])
    await several_looks()

    assert device.said() == [SERVED_BUILD]
    word = next(frame for frame in device.frames if frame["type"] == "update.ready")
    device_frame_validator("UpdateReady").validate(word)


async def test_a_request_that_does_not_ask_for_it_is_not_told(device: Device) -> None:
    """An app's: the queue goes on as well, because nobody waits for the moment."""
    await device.send("first")
    await device.send("second", mode="queue")
    await device.refuses(from_an_app())

    await device.turn_ends()
    await device.turn_ends()
    await several_looks()

    assert device.agent.sent == ["first", "second"]
    assert device.said() == []


async def test_requests_that_start_work_are_counted_as_the_sessions_they_are_for(
    device: Device,
) -> None:
    async with a_request(device), a_request(device):
        assert await device.refuses(from_the_gateway()) == "2 sessions are running"


async def test_a_request_and_the_session_it_has_started_are_one(device: Device) -> None:
    async with a_turn(device), a_request(device):
        assert await device.refuses(from_the_gateway()) == "1 session is running"


# ------------------------------------------------------------ the moment is kept


async def test_the_moment_between_two_queued_messages_is_seen_and_kept(
    device: Device, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A computer whose queue never ends has no other, and no look each second would find it."""
    monkeypatch.setattr(device_update, "LOOK_EVERY", LONG)
    await device.send("first")
    await device.send("second", mode="queue")
    await device.refuses(from_the_gateway())

    await device.turn_ends()

    assert device.said() == [SERVED_BUILD]
    assert device.agent.sent == ["first"]
    assert device.waiting() == ["second"]


async def test_the_queue_goes_on_after_the_moment_when_no_request_comes(
    device: Device, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(device_update, "LOOK_EVERY", LONG)
    monkeypatch.setattr(device_update, "KEPT_FOR", QUICK)
    await device.send("first")
    await device.send("second", mode="queue")
    await device.refuses(from_the_gateway())

    await device.turn_ends()
    assert device.agent.sent == ["first"]

    await until(lambda: device.agent.sent == ["first", "second"])
    assert device.said() == [SERVED_BUILD]


async def test_the_queue_goes_on_at_once_when_the_request_comes_too_late(device: Device) -> None:
    """The person has opened a terminal meanwhile, so the moment is gone."""
    await device.send("first")
    await device.send("second", mode="queue")
    await device.refuses(from_the_gateway())
    await device.turn_ends()

    async with a_terminal(device):
        await device.refuses(from_the_gateway())
        await until(lambda: device.agent.sent == ["first", "second"])


def test_the_queue_waits_for_five_seconds_at_most() -> None:
    assert device_update.KEPT_FOR <= 5


async def test_an_apps_message_is_served_during_the_moment_and_the_queue_behind_it_waits(
    device: Device,
) -> None:
    await device.offers()

    await device.send("from the person")
    await device.send("for later", mode="queue")
    assert device.agent.sent == ["from the person"]

    await device.turn_ends()
    assert device.agent.sent == ["from the person"]


async def test_an_apps_message_does_not_overtake_what_waits_during_the_moment(
    device: Device,
) -> None:
    await device.send("first")
    await device.send("second", mode="queue")
    await device.refuses(from_the_gateway())
    await device.turn_ends()
    assert device.agent.sent == ["first"]

    await device.send("from the person")

    assert device.agent.sent == ["first", "second"]
    assert device.waiting() == ["from the person"]


async def test_the_accepted_update_keeps_the_queue_for_the_next_client(
    device: Device, updater: Updater, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Long after the moment it was asked in, and whatever asks for the next message."""
    monkeypatch.setattr(device_update, "KEPT_FOR", QUICK)
    await device.takes()

    await several_looks()
    await drain(device.hub, device.entry)

    assert updater.builds == [SERVED_BUILD]
    assert device.agent.sent == ["first"]
    assert device.waiting() == ["second"]


async def test_a_message_that_waited_for_its_session_stays_for_the_next_client(
    device: Device,
) -> None:
    """A rename, say, holds the session as its turn ends, and the update is accepted just then."""
    await device.send("first")
    await device.send("second", mode="queue")
    async with device.entry.lock:
        await device.agent.finish()
        device.hub.schedule_drain(device.entry)
        await several_looks()
    await device.updates.request(from_the_gateway())

    await drain(device.hub, device.entry)

    assert device.agent.sent == ["first"]
    assert device.waiting() == ["second"]


@pytest.mark.parametrize("taken", [False, True], ids=["moment", "installing"])
async def test_what_a_terminal_works_on_is_never_held(device: Device, taken: bool) -> None:
    """Its CLI is not the client's, and a restart does not touch it."""
    cli = FakeAttachment("sess-tui")
    await device.hub.attach_registered(cli)
    entry = device.hub.entry("sess-tui")
    await tick(device.hub, entry, running=True)
    await device.hub.send({"id": "m-1", "session_id": "sess-tui", "text": "next"})
    await device.offers(taken)

    await tick(device.hub, entry, running=False)

    assert [text for _, text in cli.injected] == ["next"]


async def test_no_command_is_typed_into_a_terminal_while_an_update_installs(
    device: Device,
) -> None:
    """The restart could come between its keys. The next client types it."""
    await device.hub.attach_registered(FakeAttachment("sess-tui"))
    entry = device.hub.entry("sess-tui")
    entry.queue = [{"id": "c-1", "text": "/compact", "command": CommandLine("compact", None, ())}]
    assert not await device.updates.holds(entry)
    await device.takes()
    assert await device.updates.holds(entry)
    entry.queue[0].pop("command")
    assert not await device.updates.holds(entry), "a message goes in as ever"


class AgentOfItsOwn(FakeRunner):
    """An agent in a process that goes on when the client stops, as Codex's shared one does."""

    outlives_client = True

    def carried(self) -> dict[str, Any]:
        return {}


@pytest.mark.parametrize("taken", [False, True], ids=["moment", "installing"])
async def test_an_agent_that_outlives_the_client_is_never_held(device: Device, taken: bool) -> None:
    device.entry.runner = AgentOfItsOwn(device.entry.channel)
    await device.send("first")
    await device.send("second", mode="queue")
    await device.offers(taken)

    await device.turn_ends()

    assert device.agent.sent == ["first", "second"]


@pytest.mark.parametrize("taken", [False, True], ids=["moment", "installing"])
async def test_a_due_resume_waits_for_the_update_and_stays_due(
    device: Device, updater: Updater, taken: bool
) -> None:
    """A35: the next client sends it, or this one when nothing came of the update."""
    now = limit_helpers.Clock(NOW_MS)
    resumes = device.hub.resumes = ResumeScheduler(device.hub, now)
    await resumes.set_request({"session_id": "sess-1", "at": NOW_MS + 2 * MINUTE_MS})
    scheduled = device.entry.session.resume
    assert scheduled is not None
    await device.offers(taken)
    now.now += 2 * MINUTE_MS

    await resumes.tick()
    assert device.agent.sent == []
    assert device.entry.session.resume == scheduled

    updater.end(1)
    device.updates.new_link()
    await until(lambda: not device.updates.installing)
    await resumes.tick()
    assert device.agent.sent == [RESUME_PROMPT]


async def test_a_resume_on_its_way_gives_way_to_the_update(
    device: Device, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its turn would end with the client; put off, it is the next client's to send."""
    now = limit_helpers.Clock(NOW_MS)
    resumes = device.hub.resumes = ResumeScheduler(device.hub, now)
    await resumes.set_request({"session_id": "sess-1", "at": NOW_MS + 2 * MINUTE_MS})
    channel = device.entry.channel
    say = channel.publish_summary

    async def as_it_is_announced() -> None:
        await say()
        if not device.updates.installing:
            await device.updates.request(from_the_gateway())

    monkeypatch.setattr(channel, "publish_summary", as_it_is_announced)
    now.now += 2 * MINUTE_MS
    await resumes.tick()

    assert device.updates.installing
    assert device.agent.sent == []
    assert device.entry.session.resume is not None
    assert device.entry.session.resume.at == now.now + MINUTE_MS


# ------------------------------------------------------------ how long the gateway waits


async def test_the_moment_is_offered_again_after_half_a_minute(
    device: Device, clock: Clock
) -> None:
    await device.offers()

    clock.now += 29
    await several_looks()
    assert device.said() == [SERVED_BUILD]

    clock.now += 1
    await until(lambda: device.said() == [SERVED_BUILD] * 2)


async def test_the_queue_is_held_up_no_more_than_once_in_half_a_minute(
    device: Device, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A gateway that wants nothing any more must not slow a busy computer down."""
    monkeypatch.setattr(device_update, "LOOK_EVERY", LONG)
    monkeypatch.setattr(device_update, "KEPT_FOR", QUICK)
    await device.send("1")
    for text in ("2", "3", "4"):
        await device.send(text, mode="queue")
    await device.refuses(from_the_gateway())
    await device.turn_ends()
    await until(lambda: device.agent.sent == ["1", "2"])

    await device.turn_ends()
    assert device.agent.sent == ["1", "2", "3"]

    clock.now += 30
    await device.turn_ends()
    assert device.agent.sent == ["1", "2", "3"]
    assert device.said() == [SERVED_BUILD] * 2


async def test_a_new_link_ends_the_wait(device: Device) -> None:
    """What the gateway wants, it asks for again over the new one."""
    async with a_terminal(device):
        await device.refuses(from_the_gateway())
        device.updates.new_link()
    await several_looks()
    assert device.said() == []

    await device.offers()
    assert device.said() == [SERVED_BUILD]


async def test_a_new_link_ends_the_moment(device: Device) -> None:
    await device.send("first")
    await device.send("second", mode="queue")
    await device.refuses(from_the_gateway())
    await device.turn_ends()
    assert device.agent.sent == ["first"]

    device.updates.new_link()

    await until(lambda: device.agent.sent == ["first", "second"])


async def test_an_accepted_update_ends_the_wait(
    device: Device, clock: Clock, updater: Updater
) -> None:
    """One that fails is a person's to look at, and is not asked for again by itself."""
    await device.offers(taken=True)

    clock.now += 30
    await several_looks()
    updater.end(1)
    await until(lambda: not device.updates.installing)
    await several_looks()

    assert device.said() == [SERVED_BUILD]


@pytest.mark.parametrize("build", [OTHER_BUILD, RUNNING_BUILD])
async def test_a_request_for_another_build_ends_the_wait(device: Device, build: str) -> None:
    async with a_terminal(device):
        await device.refuses(from_the_gateway())
        await device.refuses(from_an_app(build))

    await several_looks()

    assert device.said() == []


async def test_the_gateway_is_told_of_the_build_it_asked_for_last(device: Device) -> None:
    async with a_terminal(device):
        await device.refuses(from_the_gateway())
        await device.refuses(from_the_gateway(OTHER_BUILD))

    await until(lambda: device.said() != [])
    await several_looks()

    assert device.said() == [OTHER_BUILD]


async def test_an_apps_request_for_the_same_build_changes_nothing(device: Device) -> None:
    async with a_terminal(device):
        await device.refuses(from_the_gateway())
        await device.refuses(from_an_app())

    await until(lambda: device.said() == [SERVED_BUILD])


# ------------------------------------------------------------ while it installs


async def test_the_queue_goes_on_when_the_update_fails(device: Device, updater: Updater) -> None:
    await device.takes()

    updater.end(1)

    await until(lambda: device.agent.sent == ["first", "second"])
    assert len(device.failures()) == 1
    assert not device.updates.installing


@pytest.mark.parametrize("reason", [OSError("no fork"), RcError("not_found", "no rc-client")])
async def test_an_updater_that_cannot_start_is_a_failed_update(
    device: Device, monkeypatch: pytest.MonkeyPatch, reason: Exception
) -> None:
    async def spawn(build: str) -> Updater:
        raise reason

    monkeypatch.setattr(device_update, "spawn_self_update", spawn)
    await device.updates.request(from_an_app())

    await until(lambda: not device.updates.installing)

    assert device.failures() == ["the updater could not start"]


async def test_nothing_starts_between_the_installed_update_and_the_restart(
    device: Device, updater: Updater
) -> None:
    await device.takes()

    updater.end(0)
    await several_looks()
    await drain(device.hub, device.entry)

    assert device.agent.sent == ["first"]
    assert device.updates.installing


async def test_an_update_that_nothing_restarts_the_client_for_lets_go_in_the_end(
    device: Device, updater: Updater, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No service manager runs it, so it goes on as it is rather than refuse work for ever."""
    monkeypatch.setattr(device_update, "RESTART_WAIT", QUICK)
    await device.takes()

    updater.end(0)

    await until(lambda: device.agent.sent == ["first", "second"])
    assert device.failures() == [device_update.NOT_RESTARTED]
    assert not device.updates.installing


async def test_an_updater_that_hangs_does_not_keep_the_computer_from_its_work(
    device: Device, updater: Updater, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(device_update, "INSTALL_LIMIT", QUICK)
    await device.takes()

    await until(lambda: device.agent.sent == ["first", "second"])
    await device.turn_ends()
    assert device.failures() == []
    # It may come to its end yet, and two of them would be at the same files.
    assert await device.refuses(from_the_gateway()) == "an update is already running"
    assert updater.builds == [SERVED_BUILD]

    updater.end(1)
    await until(lambda: len(device.failures()) == 1)
    assert (await device.updates.request(from_an_app()))["accepted"] is True


def test_new_work_is_kept_out_for_as_long_as_the_gateway_waits_at_most() -> None:
    assert device_update.INSTALL_LIMIT <= 300


async def test_the_stop_for_the_restart_lets_nothing_go(device: Device) -> None:
    await device.takes()

    await device.updates.stop()
    await several_looks()
    await drain(device.hub, device.entry)

    assert device.agent.sent == ["first"]
    assert device.updates.installing


async def test_a_client_that_is_stopping_takes_no_update(device: Device, updater: Updater) -> None:
    """`service stop` is not undone by an update that arrives a moment later."""
    device.hub.begin_close()

    assert await device.refuses(from_the_gateway()) == "this device is stopping"
    assert updater.builds == [] and not device.updates.installing


# ------------------------------------------------------------ the whole daemon


def gateway_request(request_id: str) -> dict[str, Any]:
    """The gateway's own request as the protocol's worked example has it."""
    frame: dict[str, Any] = load_fixture("device/forwarded/device.update.notify.json")
    return {**frame, "id": request_id}


async def test_a_computer_that_always_has_work_takes_the_update(
    recorded_build: str,
    running_daemon: tuple[Daemon, FakeGateway],
    updater: Updater,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(device_update, "KEPT_FOR", LONG)
    daemon, server = running_daemon
    entry = driven_session(daemon)
    agent = FakeRunner(entry.channel)
    entry.runner = agent
    await agent.send("first")
    hold_a_message(entry)

    asked = gateway_request("g-1")
    refused = await request(server, asked)
    assert refused["error"] == {"code": "conflict", "message": "1 session is running"}

    await agent.finish()
    daemon.hub.schedule_drain(entry)
    word = await server.wait_for("update.ready")
    device_frame_validator("UpdateReady").validate(word)
    assert word["build"] == asked["build"]

    taken = await request(server, gateway_request("g-2"))
    assert taken["result"] == {"accepted": True, "from": recorded_build}
    await until(lambda: updater.builds == [asked["build"]])
    assert agent.sent == ["first"]
    assert len(entry.queue) == 1


async def test_a_request_that_waits_for_its_agent_holds_an_update_back(
    recorded_build: str,
    running_daemon: tuple[Daemon, FakeGateway],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It is work the person has asked for, though no session shows it yet."""
    daemon, server = running_daemon
    given_up = asyncio.Event()

    async def wait(agent: str, timeout: float) -> bool:
        await given_up.wait()
        return False

    monkeypatch.setattr(device_update, "LOOK_EVERY", QUICK)
    monkeypatch.setattr(daemon, "_may_act", lambda agent: False)
    monkeypatch.setattr(daemon._startup, "wait", wait)
    await server.send({"type": "session.create", "id": "c-1", "from": "app-1", "agent": "claude"})

    refused = await request(server, gateway_request("g-1"))
    assert refused["error"]["message"] == "1 session is running"

    given_up.set()
    await server.wait_for("update.ready")


async def test_what_starts_work_is_refused_until_the_update_has_failed(
    recorded_build: str, running_daemon: tuple[Daemon, FakeGateway], updater: Updater
) -> None:
    _, server = running_daemon
    await update_request(server, SERVED_BUILD, "u-1")

    async def refusal(kind: str, request_id: str) -> dict[str, Any]:
        reply = await request(server, {"type": kind, "id": request_id, "from": "app-1"})
        error: dict[str, Any] = reply["error"]
        return error

    assert {kind: await refusal(kind, kind) for kind in STARTS_WORK} == dict.fromkeys(
        STARTS_WORK, UPDATING
    )

    updater.end(1)
    await server.wait_for("update.failed")
    assert (await refusal("session.send", "again"))["code"] == "not_found"


async def test_nothing_but_what_starts_work_is_refused_while_an_update_installs(
    running_daemon: tuple[Daemon, FakeGateway], monkeypatch: pytest.MonkeyPatch
) -> None:
    daemon, _ = running_daemon
    kinds = list(daemon._requests())

    async def serve(frame: dict[str, Any]) -> dict[str, Any]:
        return {}

    monkeypatch.setattr(daemon, "_requests", lambda: dict.fromkeys(kinds, serve))
    daemon.updates.installing = True

    refused = []
    for kind, handler in daemon._handlers().items():
        try:
            await handler({"type": kind})
        except RcError as exc:
            refused.append((kind, exc.code, exc.message))

    assert sorted(refused) == [(kind, *UPDATING.values()) for kind in sorted(STARTS_WORK)]


async def test_hello_says_that_the_device_tells_when_it_is_free(
    running_daemon: tuple[Daemon, FakeGateway],
) -> None:
    _, server = running_daemon
    hello = server.frames("hello")[0]
    assert hello["update_notify"] is True
    device_frame_validator("Hello").validate(hello)


async def test_a_link_that_comes_back_while_an_update_installs_says_so(
    recorded_build: str,
    running_daemon: tuple[Daemon, FakeGateway],
    updater: Updater,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The gateway would take a `hello` without it for the end of the update."""
    _, server = running_daemon
    monkeypatch.setattr(gateway, "BACKOFF_STEPS", (QUICK,))
    await update_request(server, SERVED_BUILD, "u-1")
    # What the updater does first. The process that says `hello` is still the old one.
    write_build(SERVED_BUILD)

    await server.close_current()
    await until(lambda: len(server.frames("hello")) == 2, timeout=10)
    first, second = server.frames("hello")
    assert "updating" not in first and second["updating"] is True
    assert second["client_build"] == RUNNING_BUILD
    device_frame_validator("Hello").validate(second)

    updater.end(1)
    await server.wait_for("update.failed")
    await server.close_current()
    await until(lambda: len(server.frames("hello")) == 3, timeout=10)
    assert "updating" not in server.frames("hello")[2]


async def test_what_the_gateway_waited_for_ends_with_the_link(
    recorded_build: str,
    running_daemon: tuple[Daemon, FakeGateway],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daemon, server = running_daemon
    monkeypatch.setattr(device_update, "LOOK_EVERY", QUICK)
    monkeypatch.setattr(gateway, "BACKOFF_STEPS", (QUICK,))
    entry = driven_session(daemon)
    be_running(entry)
    await request(server, gateway_request("g-1"))

    await server.close_current()
    await until(lambda: len(server.frames("hello")) == 2 and daemon.link.connected, timeout=10)
    entry.session.state = "idle"
    await several_looks()

    assert server.frames("update.ready") == []
