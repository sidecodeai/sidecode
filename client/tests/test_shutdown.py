"""Stopping the daemon stops every part of it and writes what it knows, whatever one part does.

One part that raised used to end the stop there: the sessions' processes were left running and the
last changes to the registry were lost. What the next daemon goes on from is written down as well
(A86), whatever part takes long and however soon the stop comes.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
from collections.abc import Awaitable, Callable, Iterator
from operator import attrgetter
from pathlib import Path
from typing import Any

import pytest

from rc_client import daemon as daemon_module
from rc_client.agents.claude import transcripts
from rc_client.agents.codex import rollouts
from rc_client.config import Config, database_path
from rc_client.daemon import AGENT_REQUESTS, RECORD_REQUESTS, Daemon
from rc_client.errors import Stopping as DeviceStopping
from rc_client.instance_lock import lock_path
from rc_client.models import Session
from rc_client.registry import Registry
from rc_client.sessions import carried
from tests.process_helpers import promptly
from tests.restart_helpers import until
from tests.test_instance_lock import is_free

# Every part of the daemon, in the order it is stopped.
PARTS = [
    "_startup.stop",
    "updates.stop",
    "hub.resumes.stop",
    "hub.come_to_rest",
    "mirror.stop",
    "codex.quiesce",
    "attach.stop",
    "_write_down",
    "codex.stop",
    "grok.stop",
    "hub.close",
    "pi_socket.stop",
    "terminals.stop",
    "link.stop",
    "_sign_off",
]


def daemon_here() -> Daemon:
    """The daemon of this home, whose gateway is not there."""
    return Daemon(
        Config(
            gateway_origin="http://127.0.0.1:9",
            device_id="dev-1",
            device_token="tok-1",
            name="test-device",
        )
    )


class Stopping:
    """A daemon that writes down each part it has stopped, the last thing it has to write."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.daemon = daemon_here()
        assert self.daemon.instance_lock.try_acquire()
        self.failing: str | None = None
        self.failure: BaseException = OSError("gone")
        self._stopped: list[str] = []
        for part in PARTS:
            owner, _, name = part.rpartition(".")
            held_by = attrgetter(owner)(self.daemon) if owner else self.daemon
            monkeypatch.setattr(held_by, name, self._told(part, getattr(held_by, name)))

    def _told(
        self, part: str, stop: Callable[[], Awaitable[None]]
    ) -> Callable[[], Awaitable[None]]:
        async def stop_and_tell() -> None:
            await stop()
            self._stopped.append(part)
            self.daemon.registry.set_kv("stopped", " ".join(self._stopped))
            if part == self.failing:
                raise self.failure

        return stop_and_tell

    def written(self) -> list[str]:
        """The parts that were stopped, as the next daemon on this home reads it."""
        registry = Registry(database_path())
        try:
            return (registry.get_kv("stopped") or "").split()
        finally:
            registry.close()


@pytest.fixture
def stopping(monkeypatch: pytest.MonkeyPatch) -> Stopping:
    return Stopping(monkeypatch)


@pytest.mark.parametrize("failure", [OSError("gone"), asyncio.CancelledError()], ids=repr)
@pytest.mark.parametrize("failing", PARTS)
async def test_a_part_that_fails_to_stop_keeps_no_other_from_it(
    stopping: Stopping, failing: str, failure: BaseException
) -> None:
    stopping.failing, stopping.failure = failing, failure

    await stopping.daemon.shutdown()

    assert stopping.written() == PARTS
    assert is_free(lock_path())


async def test_a_task_of_the_daemon_that_had_failed_keeps_nothing_from_stopping(
    stopping: Stopping,
) -> None:
    async def fails() -> None:
        raise OSError("the log of the loop is gone")

    async def goes_on() -> None:
        await asyncio.Event().wait()

    failed = asyncio.create_task(fails(), name="loop-lag")
    going = asyncio.create_task(goes_on(), name="attachment-sweep")
    stopping.daemon._lag_task, stopping.daemon._sweep_task = failed, going
    await asyncio.wait({failed})

    await stopping.daemon.shutdown()

    assert going.cancelled()
    assert stopping.written() == PARTS


async def test_an_agent_s_service_that_fails_to_stop_keeps_no_other_from_it(
    stopping: Stopping,
) -> None:
    stopped: list[str] = []

    class Service:
        def __init__(self, name: str) -> None:
            self.name = name

        async def start(self, *args: Any) -> None:
            return None

        async def stop(self) -> None:
            stopped.append(self.name)
            raise OSError("gone")

    stopping.daemon._services += [Service("first"), Service("second")]

    await stopping.daemon.shutdown()

    assert stopped == ["first", "second"]
    assert stopping.written() == PARTS


async def test_a_stop_that_is_cut_short_still_writes_what_the_daemon_knows(
    stopping: Stopping, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second Ctrl-C ends the wait for a part that does not stop."""
    reached = asyncio.Event()

    async def never_stops() -> None:
        reached.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(stopping.daemon.codex, "stop", never_stops)
    stop = asyncio.create_task(stopping.daemon.shutdown())
    await promptly(reached.wait())

    stop.cancel()

    with pytest.raises(asyncio.CancelledError):
        await promptly(stop)
    assert stopping.written() == PARTS[: PARTS.index("codex.stop")]
    assert is_free(lock_path())


# ------------------------------------------ what the next daemon goes on from


def waits(daemon: Daemon, text: str) -> list[dict[str, Any]]:
    """Up next of a session in which a message waits."""
    session = Session(
        session_id="sess-1",
        device_id="dev-1",
        agent="claude",
        cwd="/repo",
        state="idle",
        origin="remote",
        control="remote",
        held=True,
    )
    entry = daemon.hub.register_mirrored(session)
    entry.queue.append({"id": "m-1", "text": text, "ts": 1})
    return entry.queue


def left(registry: Registry) -> dict[str, list[str]] | None:
    """The messages a daemon has left the next one, by their sessions; None without a record."""
    raw = registry.get_kv(carried.KEY)
    if raw is None:
        return None
    sessions = {name: json.loads(text) for name, text in json.loads(raw)["sessions"].items()}
    return {name: [item["text"] for item in each["queue"]] for name, each in sessions.items()}


def left_here() -> dict[str, list[str]] | None:
    registry = Registry(database_path())
    try:
        return left(registry)
    finally:
        registry.close()


async def test_what_is_left_for_the_next_daemon_does_not_wait_for_a_part_that_takes_long(
    stopping: Stopping, monkeypatch: pytest.MonkeyPatch
) -> None:
    """launchd kills a daemon twelve seconds after it was asked to stop, done or not.

    What the part was busy with may change a session after all, and the last word is the record's.
    """
    monkeypatch.setattr(daemon_module, "RECORD_WAIT", 0.05)
    daemon = stopping.daemon
    queue = waits(daemon, "next")
    done = asyncio.Event()
    monkeypatch.setattr(daemon.mirror, "stop", done.wait)

    stop = asyncio.create_task(daemon.shutdown())
    await until(lambda: left(daemon.registry) is not None, "the record")
    assert left(daemon.registry) == {"sess-1": ["next"]}
    queue.clear()
    done.set()
    await promptly(stop)
    assert left_here() == {}


@pytest.mark.parametrize("kind", sorted(AGENT_REQUESTS | RECORD_REQUESTS))
async def test_a_request_that_comes_during_the_stop_is_refused(
    stopping: Stopping, kind: str
) -> None:
    """Whatever it would change, the next daemon knows nothing of it."""
    waits(stopping.daemon, "next")
    handle = stopping.daemon._handlers()[kind]
    stopping.daemon.hub.begin_close()
    with pytest.raises(DeviceStopping):
        await promptly(handle({"id": "r-1", "session_id": "sess-1", "agent": "claude"}))


@pytest.fixture
def unheard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """The times the process was asked to stop while no daemon listened, which would have ended it.

    The daemon of the test finds no session that happens to be on this machine.
    """
    monkeypatch.setattr(transcripts, "PROJECTS_DIR", tmp_path / "claude")
    monkeypatch.setattr(rollouts, "SESSIONS_DIR", tmp_path / "codex")
    asked: list[int] = []
    before = signal.signal(signal.SIGTERM, lambda number, _: asked.append(number))
    yield asked
    signal.signal(signal.SIGTERM, before)


async def test_a_stop_during_the_start_leaves_what_the_last_daemon_left(
    stopping: Stopping, monkeypatch: pytest.MonkeyPatch, unheard: list[int]
) -> None:
    """A daemon reads the record once, and two updates in a row may stop it a moment later."""
    waits(stopping.daemon, "next")
    await stopping.daemon.shutdown()
    following = daemon_here()

    async def told_to_stop() -> None:
        assert left(following.registry) is None, "it has been taken up"
        os.kill(os.getpid(), signal.SIGTERM)

    monkeypatch.setattr(following, "_prepare_attachment", told_to_stop)
    await promptly(following.run())
    assert unheard == []
    assert left_here() == {"sess-1": ["next"]}


async def test_a_start_that_fails_leaves_the_next_one_nothing_to_fail_on(
    stopping: Stopping, monkeypatch: pytest.MonkeyPatch, unheard: list[int]
) -> None:
    waits(stopping.daemon, "next")
    await stopping.daemon.shutdown()
    following = daemon_here()

    async def fails() -> None:
        raise OSError("gone")

    monkeypatch.setattr(following, "_prepare_attachment", fails)
    with pytest.raises(OSError, match="gone"):
        await promptly(following.run())
    following.registry.close()
    assert left_here() is None
