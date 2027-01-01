"""Amendments A36, A56 and A86: the gateway brings every device to the wheel it serves.

Updating a client used to be a person's job — an app drew "Update available" on the row and
somebody pressed Update, on every machine, after every release. The gateway does it itself now,
and this module is the whole policy, so the hub keeps routing frames and one place decides who is
asked, when, and how often. Whether a restart would cut anything short is the device's to say, in
its reply (A22): the gateway only chooses the moment.

The rules, from §8 rule 18:

* A ``hello`` whose ``client_build`` is neither null nor the served build earns one attempt: a
  ``device.update`` sent on the gateway's own account (``from: "gateway"``, ``notify: true``), and
  again until the device accepts it or cannot update itself.
* The device is asked at the first of these moments, counted from that hello or from the last ask,
  and never sooner than ten minutes after the last ask:

  - It has been quiet for two minutes: none of its sessions that is driven or attached
    (``control`` ``remote`` or ``shared``) has had a turn in progress or a message queued. The
    clock starts over whenever that changes, and the device's summaries say so.
  - Ten minutes have gone by. A client that follows A86 (``update_notify`` in its hello) is asked
    whatever it is doing, because only it can tell what its restart would cut short. An older one
    refuses while any session works, so it is asked at the first instant nothing in it is busy:
    the pause between two turns is all that a computer which always works offers.
  - Six hours have gone by: it is asked anyway.

* ``update.ready`` is a device that was in use when it was asked saying that it is free. It is
  asked at once, however long ago the last ask was.
* ``conflict`` means that the device is in use. Any other error and no answer at all are read the
  same way: a computer that was too busy to answer once is not left alone until its link drops.
* ``unsupported`` means the client cannot update itself, having been installed from source. It is
  left alone for as long as the connection lasts.
* A failure — ``update.failed``, or a device that never comes back — is a person's to look at. The
  build that failed is remembered on the device row (``update_failed_build``, written by the hub),
  and no automatic attempt follows until an app retries or the gateway serves a newer wheel.

A restart needs no state of its own: every connected device re-says ``hello``, and the policy runs
again from there.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from .connections import DeviceConnection
from .devices import UPDATE_RUNNING, DeviceRecord
from .frames import (
    DEVICE_UPDATE,
    ERROR_CONFLICT,
    ERROR_UNSUPPORTED,
    Frame,
    object_field,
    text_field,
)
from .logging import logger

log = logger("rc_gateway.auto_update")

#: The least time between two asks of one device (A36, A56), unless it says that it is free (A86).
UPDATE_RETRY_SECONDS = 600.0
#: How long a device must have been left alone before it is asked (A56).
UPDATE_QUIET_SECONDS = 120.0
#: How long a device that is not left alone is waited for (A86). Then a client that tells when it is
#: free is asked whatever it is doing, and an older one at the first instant nothing in it is busy.
UPDATE_SOON_SECONDS = 600.0
#: How long a device that is never quiet is waited for, before it is asked anyway (A56).
UPDATE_PATIENCE_SECONDS = 6 * 60 * 60.0

#: A turn in progress, as a session's `state` says it (A22). Together with `queued`, what keeps a
#: device from being updated, in a session the device drives or is attached to.
BUSY_STATES = frozenset({"starting", "running", "needs_approval", "needs_input"})
#: The sessions a person can be working in: the device drives them or is attached.
DRIVEN_CONTROLS = frozenset({"remote", "shared"})

_ACCEPTED = "accepted"
_BUSY = "busy"
_UNSUPPORTED = "unsupported"
_UNANSWERED = "unanswered"


@dataclass(frozen=True)
class DeviceUpdates:
    """What the policy needs from the hub, as callables, so a test can drive it without one."""

    #: Send a gateway-originated request to this device and wait for its reply. An accepted
    #: ``device.update`` moves the device to ``updating`` on the way back through the hub, exactly
    #: as an app's does (A22), so this policy only decides who is asked and when.
    ask: Callable[[DeviceConnection, Frame], Awaitable[Frame | None]]
    #: The connection that currently holds the device's slot, if any.
    connection: Callable[[str], DeviceConnection | None]
    #: The stored device row: its build, its update state and the build that last failed on it.
    record: Callable[[str], Awaitable[DeviceRecord | None]]


@dataclass(frozen=True)
class UpdatePace:
    """How soon, how patiently and how often a device is asked (A56, A86)."""

    #: The least time between two asks of one device.
    retry: float = UPDATE_RETRY_SECONDS
    #: How long a device must have been left alone before it is asked.
    quiet: float = UPDATE_QUIET_SECONDS
    #: How long a device that is not left alone is waited for, before its first chance is taken.
    soon: float = UPDATE_SOON_SECONDS
    #: How long a device that is never quiet is waited for, before it is asked anyway.
    patience: float = UPDATE_PATIENCE_SECONDS


@dataclass
class _Watch:
    """One device's automatic update, for as long as the connection that earned it lives."""

    #: The connection this belongs to. A replacement starts over, as A36's "while it stays
    #: connected" means this socket and not the machine.
    connection_id: str
    #: Its hello said ``update_notify``: the client says itself when nothing holds an update back
    #: any more, so it may be asked while it works (A86).
    tells: bool = False
    #: It said ``update.ready`` since it was last asked (A86).
    ready: bool = False
    #: The sessions that keep the device from being updated: the hello's, then every summary since.
    busy: set[str] = field(default_factory=set)
    #: When the device last became quiet, or ``None`` while it is not. On the monotonic clock.
    quiet_since: float | None = None
    #: Set whenever the device turns busy or quiet or says that it is free, so that a parked
    #: attempt looks again.
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    #: The earliest the device may be asked again, once it has been asked.
    not_before: float = 0.0
    task: asyncio.Task[None] | None = None
    #: The device answered `unsupported`: it cannot update itself, so it is never asked again.
    unsupported: bool = False

    def note(self, session_id: str, busy: bool) -> None:
        """One session of the device is busy now, or is not."""
        was_busy = bool(self.busy)
        if busy:
            self.busy.add(session_id)
        else:
            self.busy.discard(session_id)
        if bool(self.busy) != was_busy:
            self.quiet_since = None if self.busy else time.monotonic()
            self.changed.set()

    def replace(self, busy: set[str]) -> None:
        """What a hello says is busy, in place of what was known."""
        for session_id in self.busy - busy:
            self.note(session_id, False)
        for session_id in busy:
            self.note(session_id, True)


class AutoUpdate:
    """Asks devices to install the served wheel, one attempt per device at a time (A36, A56)."""

    def __init__(
        self,
        updates: DeviceUpdates,
        *,
        served_build: Callable[[], str | None],
        pace: UpdatePace = UpdatePace(),
    ) -> None:
        self._updates = updates
        self._build = served_build
        self._pace = pace
        self._watches: dict[str, _Watch] = {}

    def served_build(self) -> str | None:
        """The build the gateway serves, or None in a checkout that has never built a wheel."""
        return self._build()

    def on_hello(
        self,
        connection: DeviceConnection,
        client_build: str | None,
        summaries: list[Frame],
        *,
        tells: bool = False,
    ) -> None:
        """A device announced itself: bring it to the served build unless it is already there.

        This runs on the device's read loop, so it only spawns the attempt: asking waits for the
        device's reply, and waiting here would hold the very loop that has to deliver it.
        ``summaries`` are the sessions the hello listed, from which the device's quiet is known,
        and ``tells`` is its ``update_notify`` (A86).
        """
        device_id = connection.device_id
        watch = self._watches.get(device_id)
        if watch is not None and watch.connection_id != connection.id:
            self._cancel(device_id)
            watch = None
        build = self._build()
        if build is None or not client_build or client_build == build:
            return
        if watch is not None and (watch.unsupported or _running(watch)):
            return
        busy = {text_field(item, "session_id") for item in summaries if is_busy(item)}
        if watch is None:
            watch = _Watch(connection_id=connection.id, quiet_since=time.monotonic())
            self._watches[device_id] = watch
        watch.replace(busy)
        # A hello after an attempt that ended is a new attempt, not a repeat of that one.
        watch.not_before = 0.0
        watch.tells = tells
        watch.ready = False
        watch.task = asyncio.create_task(self._pursue(connection))

    def on_session_change(self, device_id: str, summary: Frame) -> None:
        """A session of this device changed: it may have left the device busy, or quiet."""
        watch = self._watches.get(device_id)
        if watch is not None:
            watch.note(text_field(summary, "session_id"), is_busy(summary))

    def on_session_removed(self, device_id: str, session_id: str) -> None:
        watch = self._watches.get(device_id)
        if watch is not None:
            watch.note(session_id, False)

    def on_ready(self, connection: DeviceConnection) -> None:
        """The device says that nothing holds an update back any more (``update.ready``, A86).

        Kept until the next ask, so one that comes right behind the refusal is not lost while the
        attempt is still reading that. It means nothing to a device that no attempt waits for.
        """
        watch = self._watches.get(connection.device_id)
        if watch is not None and watch.connection_id == connection.id and _running(watch):
            watch.ready = True
            watch.changed.set()

    def forget(self, connection: DeviceConnection) -> None:
        """This connection is gone: drop what it earned, so the next one starts over.

        Scoped to the connection because a device that reconnects has already been given a new
        attempt by its new ``hello``, and that one is not this one's to cancel.
        """
        watch = self._watches.get(connection.device_id)
        if watch is not None and watch.connection_id == connection.id:
            self._cancel(connection.device_id)

    def stop(self) -> None:
        for device_id in list(self._watches):
            self._cancel(device_id)

    def _cancel(self, device_id: str) -> None:
        watch = self._watches.pop(device_id, None)
        if watch is not None and watch.task is not None:
            watch.task.cancel()

    async def _pursue(self, connection: DeviceConnection) -> None:
        """Ask this device for the served build when its moment comes, and again while it is in use.

        The build is read again before every attempt rather than carried from the hello: a wheel
        deployed while this one was parked is the one the device should be brought to.
        """
        device_id = connection.device_id
        while True:
            watch = self._watches.get(device_id)
            if watch is None or watch.connection_id != connection.id:
                return
            await self._wait_for_moment(watch)
            build = self._build()
            if build is None or not await self._worth_asking(connection, build):
                return
            if self._watches.get(device_id) is not watch:
                return
            if not await self._ask(connection, watch, build):
                return

    async def _ask(self, connection: DeviceConnection, watch: _Watch, build: str) -> bool:
        """Ask once. True when it is worth asking again."""
        watch.ready = False
        reply = await self._updates.ask(
            connection, {"type": DEVICE_UPDATE, "build": build, "notify": True}
        )
        watch.not_before = time.monotonic() + self._pace.retry
        outcome = _outcome(reply)
        log.info(
            "automatic client update",
            device_id=connection.device_id,
            build=build[:12],
            outcome=outcome,
        )
        if outcome == _UNSUPPORTED:
            watch.unsupported = True
        return outcome not in (_ACCEPTED, _UNSUPPORTED)

    async def _wait_for_moment(self, watch: _Watch) -> None:
        """Park until the device is to be asked, or says itself that it is free (A56, A86)."""
        since = time.monotonic()
        while not watch.ready:
            watch.changed.clear()
            wait = self._moment(watch, since) - time.monotonic()
            if wait <= 0:
                return
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(watch.changed.wait(), timeout=wait)

    def _moment(self, watch: _Watch, since: float) -> float:
        """When to ask the device, as it is now. ``since`` is its hello, or the last ask.

        Never before ``not_before``: a device that answered `conflict` is not asked again within
        the retry period, however quiet it looks to the gateway.
        """
        moments = [since + self._pace.patience]
        if watch.quiet_since is not None:
            moments.append(watch.quiet_since + self._pace.quiet)
        if watch.tells or watch.quiet_since is not None:
            moments.append(since + self._pace.soon)
        return max(min(moments), watch.not_before)

    async def _worth_asking(self, connection: DeviceConnection, build: str) -> bool:
        """Whether this device is still the one to ask, and still behind the served build."""
        device_id = connection.device_id
        if self._updates.connection(device_id) is not connection:
            return False
        record = await self._updates.record(device_id)
        if record is None or record.client_build is None or record.client_build == build:
            return False
        if record.update_state == UPDATE_RUNNING:
            return False
        if record.update_failed_build == build:
            # This wheel already failed on this machine. Hammering it would only rewrite the same
            # failure; a person's Retry, or a newer wheel, is what moves it on (A36).
            log.info("automatic client update skipped after a failure", device_id=device_id)
            return False
        return True


def is_busy(summary: Frame) -> bool:
    """Whether a session keeps its device from being updated (A56).

    Only a session the device drives or is attached to counts: a turn in progress there, or a
    message queued for it. A queue left on a session nothing holds must not stop updates for ever.
    """
    if text_field(summary, "control") not in DRIVEN_CONTROLS:
        return False
    if text_field(summary, "state") in BUSY_STATES:
        return True
    queued = summary.get("queued")
    return isinstance(queued, int) and not isinstance(queued, bool) and queued > 0


def _running(watch: _Watch) -> bool:
    return watch.task is not None and not watch.task.done()


def _outcome(reply: Frame | None) -> str:
    """Name what the device answered, in the terms A36's rules are written in."""
    if reply is None:
        return _UNANSWERED
    if reply.get("ok") is True:
        return _ACCEPTED
    code = str((object_field(reply, "error") or {}).get("code") or "")
    if code == ERROR_UNSUPPORTED:
        return _UNSUPPORTED
    if code == ERROR_CONFLICT:
        return _BUSY
    return code or "refused"
