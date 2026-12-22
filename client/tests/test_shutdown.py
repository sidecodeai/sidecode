"""Stopping the daemon stops every part of it and writes what it knows, whatever one part does.

One part that raised used to end the stop there: the sessions' processes were left running and the
last changes to the registry were lost.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from operator import attrgetter
from typing import Any

import pytest

from rc_client.config import Config, database_path
from rc_client.daemon import Daemon
from rc_client.instance_lock import lock_path
from rc_client.registry import Registry
from tests.process_helpers import promptly
from tests.test_instance_lock import is_free

# Every part of the daemon, in the order it is stopped.
PARTS = [
    "_startup.stop",
    "hub.resumes.stop",
    "mirror.stop",
    "codex.stop",
    "grok.stop",
    "attach.stop",
    "pi_socket.stop",
    "terminals.stop",
    "hub.close",
    "link.stop",
]


class Stopping:
    """A daemon that writes down each part it has stopped, the last thing it has to write."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.daemon = Daemon(
            Config(
                gateway_origin="http://127.0.0.1:9",
                device_id="dev-1",
                device_token="tok-1",
                name="test-device",
            )
        )
        assert self.daemon.instance_lock.try_acquire()
        self.failing: str | None = None
        self.failure: BaseException = OSError("gone")
        self._stopped: list[str] = []
        for part in PARTS:
            owner, _, name = part.rpartition(".")
            held_by = attrgetter(owner)(self.daemon)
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
        raise OSError("the log of the update is gone")

    async def goes_on() -> None:
        await asyncio.Event().wait()

    failed = asyncio.create_task(fails(), name="self-update")
    going = asyncio.create_task(goes_on(), name="attachment-sweep")
    stopping.daemon._update_task, stopping.daemon._sweep_task = failed, going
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
