"""The routing core: one device slot per device, request forwarding, replay fan-out.

Adapted in structure from cc-remote's ``cc_remote/relay/pairing.py`` (MIT, see
THIRD_PARTY_NOTICES.md). What is kept: one connection slot per device with replacement, a send lock
that linearises forwarding against slot changes, and the "drop the whole slow connection" rule.
What is new here: request/reply correlation with gateway-generated ``device_offline`` and
``timeout`` replies, the per-session replay buffer with per-connection cursors, and the session
index.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from collections.abc import Awaitable, Callable, Collection, Coroutine
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Protocol

from .activity import FIELD as ACTIVITY
from .activity import ActivityFeed
from .auto_update import (
    UPDATE_PATIENCE_SECONDS,
    UPDATE_QUIET_SECONDS,
    UPDATE_RETRY_SECONDS,
    UPDATE_SOON_SECONDS,
    AutoUpdate,
    DeviceUpdates,
    UpdatePace,
)
from .badge import BadgeChange, BadgeHook
from .budget import GATEWAY_PIECE_BYTES, ByteBudget, claim_all
from .catchup import (
    CATCH_UP_SECONDS,
    FETCH_SECONDS,
    OUTCOME_BACKFILLED,
    OUTCOME_FETCH_FAILED,
    OUTCOME_REPLAYED,
    OUTCOME_RESYNC,
    CatchUpHost,
    CatchUps,
)
from .connections import AppConnection, DeviceConnection, SlowClientError, encode, queued_size
from .devices import UPDATE_FAILED, UPDATE_RUNNING, DeviceStore, normalize_pairing_code
from .frames import (
    BOARD_REQUESTS,
    BRIEFLY_HELD,
    CLOSE_DEVICE_REPLACED,
    CLOSE_FORBIDDEN,
    CLOSE_SLOW_CLIENT,
    CLOSE_TOO_MANY_APPS,
    CLOSE_UNAUTHORIZED,
    DEVICE_PUSH_TYPES,
    DEVICE_UPDATE,
    DEVICE_UPDATE_FAILED,
    DEVICE_UPDATE_READY,
    DEVICE_UPLOAD,
    ERROR_AGENT_UNAVAILABLE,
    ERROR_BAD_REQUEST,
    ERROR_CONFLICT,
    ERROR_DEVICE_OFFLINE,
    ERROR_INTERNAL,
    ERROR_NOT_FOUND,
    ERROR_TIMEOUT,
    ERROR_TOO_LARGE,
    ERROR_UNSUPPORTED,
    FORWARDED_BY_DEVICE,
    FORWARDED_BY_SESSION,
    FORWARDED_TYPES,
    MAX_ATTACHMENT_BYTES,
    MAX_ATTACHMENTS,
    MAX_EVENT_BYTES,
    MAX_FILES,
    PING_INTERVAL_SECONDS,
    PROTOCOL_VERSION,
    REQUEST_TIMEOUT_SECONDS,
    SESSION_ARCHIVE,
    SESSION_HISTORY,
    SESSION_RESULT_TYPES,
    SILENT_TIMEOUT_SECONDS,
    STARTS_WORK,
    SUGGESTION_GET,
    TERMINAL_ATTACH,
    TERMINAL_CLOSE,
    TERMINAL_DETACH,
    TERMINAL_EXITED,
    TERMINAL_OPEN,
    TERMINAL_PUSH_TYPES,
    UPLOAD_PIECE_BYTES,
    UPLOAD_PIECE_CHARS,
    Frame,
    bool_field,
    error_reply,
    frame_type,
    int_field,
    object_field,
    ok_reply,
    request_id,
    text_field,
)
from .index import IndexedSession, SessionIndex
from .logging import logger
from .replay import ReplayBuffer
from .terminals import TerminalRoutes
from .unseen import next_unseen, with_mark
from .update_hold import (
    BRIEF_HOLD_SECONDS,
    HOLD_SECONDS,
    UPDATING_MESSAGE,
    HeldRequest,
    UpdateHolds,
)
from .users import UserRecord
from .views import device_view, has_available_agent, user_view

log = logger("rc_gateway.hub")

DEVICE_REPLACED_CLOSE_REASON = "replaced by a newer connection"
HEARTBEAT_TICK_SECONDS = 5.0
MAX_TRACKED_PAIRINGS = 64
#: Pairing progress is tracked only as long as the code can still be redeemed. Without this a
#: device with no agent installed never reaches the `agents` step and its entry would linger,
#: absorbing the `online` step of a later re-enrollment.
PAIRING_TRACK_SECONDS = 600.0
#: Amendment A9. A gateway-originated request carries this opaque id in `from`, so the device
#: echoes it like any other and the reply routes back here instead of to an app connection.
GATEWAY_ORIGIN_ID = "gateway"
ACTIVE_APP_WINDOW_SECONDS = 60.0
#: How long a shutdown waits for notifications that are already on their way out.
TRANSITION_DRAIN_SECONDS = 5.0
#: Amendment A13. A dropped device link is not an offline device: mobile NAT, a suspended laptop
#: and a daemon restart all look identical for a few seconds, and reporting each one as offline
#: made devices flap. `online` stays true for this long, and a reconnect inside it is invisible.
OFFLINE_GRACE_SECONDS = 20.0
#: A56. A request that was written to a link a newer connection replaced is answered `timeout`
#: this many seconds after the newer connection's `hello_ack`, if the device has not answered it on
#: the new link by then, instead of after the request timeout.
ORPHAN_GRACE_SECONDS = 10.0
#: A56. A device that accepted an update installs a wheel and restarts its service, which takes
#: longer than a dropped link does, so a link that drops under an update is waited for this long.
UPDATE_GRACE_SECONDS = 60.0
#: A56. A gateway that stops cleanly records the devices that were online; the next one, if it
#: starts within this many seconds, holds each of them online for the restart grace while it
#: reconnects, instead of reporting every device offline for the seconds a restart takes.
RESTART_WINDOW_SECONDS = 120
RESTART_GRACE_SECONDS = 30.0
#: Close codes that mean the device is not coming back, so `online` flips at once (A13, §2.5).
IMMEDIATE_OFFLINE_CLOSES = frozenset({CLOSE_UNAUTHORIZED, CLOSE_FORBIDDEN})

#: Replay buffers hold up to 4 MiB each (§6, a wire rule the gateway may not change), so the map
#: itself has to be bounded by a number whose product fits the container. 16 buffers of 4 MiB is
#: 64 MiB, which is the share `budget.py`'s arithmetic leaves for them inside `mem_limit: 512m`;
#: the old 512 stated a 2 GiB ceiling, four times the whole container. Buffers rarely fill, and
#: evicting the coldest only costs the next subscriber a `resync: true`, which the protocol
#: already handles by paging history from the device.
MAX_REPLAY_BUFFERS = 16

#: The newest `queue` snapshot per session (A6) and the device that owns each session are both
#: keyed by a session id a device chose, and entries leave only when a session is deleted or its
#: device revoked: without a cap a long-lived device grows either map without bound. A snapshot is
#: at most `MAX_EVENT_BYTES`, so 512 of them is 32 MiB; an owner is one device id, so 8192 of them
#: is under a megabyte. Evicting either costs nothing but a read: `_owner_of` falls back to the
#: index, and a session with no snapshot simply has none to replay.
MAX_TRACKED_QUEUES = 512
MAX_TRACKED_SESSION_OWNERS = 8192

#: What a device may announce in `hello` and `agents.updated`, matching what
#: `POST /api/devices/enroll` already truncates to. The per-entry ceiling is §4's event ceiling:
#: an agent description is a handful of models and modes, never larger than one event.
MAX_ANNOUNCED_AGENTS = 16
MAX_AGENT_ENTRY_BYTES = MAX_EVENT_BYTES

#: A31 aside: an account's app sockets. The web app, a phone and a Mac need three or four, so eight
#: is generous; a ninth closes the oldest rather than letting one account hold sockets until the
#: container runs out of them. Every broadcast is linear in this number.
MAX_APPS_PER_USER = 8
APP_REPLACED_CLOSE_REASON = "too many app connections for this account"

#: The gateway is holding as much of a large payload as it can, and this one has to wait. §1 has
#: no "busy", and `too_large` is the code for a payload over a documented bound — this is that
#: bound, stated in `budget.py`.
FORWARD_BUSY_MESSAGE = "the gateway is forwarding another large message; try again"
#: A78: as many pieces of files are on their way as the gateway holds at once. The app waits a
#: moment and asks how much of its file is there, so nothing is lost by it.
PIECES_BUSY_MESSAGE = "too many pieces are on their way; try again in a moment"
#: A86: what a request that waits for an update is refused with when its session is closed.
SESSION_CLOSED_MESSAGE = "the session was closed"

#: How much longer than the device has to answer a requester with no socket waits for the reply, so
#: that the timeout it hears of is the one every request ends with.
REPLY_SLACK_SECONDS = 5.0

#: Session states that mean a turn is in progress (``needs_*`` are sub-states of running, §3).
ACTIVE_STATES = frozenset({"running", "needs_approval", "needs_input"})

#: Device owners the hub has resolved (A24). Bounded because it is keyed by device, and an account
#: may hold at most `MAX_ACTIVE_DEVICES`; a deleted device's entry is dropped with its sessions.
MAX_TRACKED_OWNERS = 4096

#: A22. A device that accepted an update installs a wheel and restarts its service, so it is gone
#: for a few seconds. Past this it is not coming back on its own and the row says so.
UPDATE_TIMEOUT_SECONDS = 300.0
UPDATE_TIMEOUT_MESSAGE = "the device did not come back"


@dataclass(frozen=True)
class SessionTransition:
    """One session's state change, as the push trigger receives it."""

    previous_state: str
    state: str
    session: Frame
    #: The account that owns the device: only its registrations are notified (A24).
    owner: str
    #: The sign-ins (bearer `jti`s) of the owner's app sockets watching this session. What a watcher
    #: spares the person depends on what it is, and that is push's to decide.
    active_subscribers: frozenset[str]


TransitionHook = Callable[[SessionTransition], Awaitable[None]]


@dataclass(frozen=True)
class SessionResumeNotice:
    """A ``resume`` event a device published, as the push trigger receives it (A35, §5.15).

    This one is not a state change: the session stays idle while a resume waits, so the device's
    decision is the only thing that says a person should be told. Which statuses are worth a
    notification is push's to decide; the hub reports every one of them.
    """

    status: str
    session_id: str
    device_id: str
    #: The account that owns the device: only its registrations are notified (A24).
    owner: str
    #: As on `SessionTransition`: the sign-ins of the owner's app sockets watching this session.
    active_subscribers: frozenset[str]


ResumeHook = Callable[[SessionResumeNotice], Awaitable[None]]


class BoardHooks(Protocol):
    """The task board's hooks (A62). Only ``handle_app_frame`` is awaited, on an app's socket;
    the others run on a device's read loop and touch nothing but memory."""

    async def handle_app_frame(self, connection: AppConnection, frame: Frame) -> None: ...

    def on_session_change(
        self, previous: IndexedSession | None, indexed: IndexedSession, owner: str
    ) -> None: ...

    def on_session_dropped(self, session_id: str) -> None: ...

    def on_device_online(self, device_id: str) -> None: ...

    def on_app_detached(self, connection: AppConnection) -> None: ...


class SuggestionHooks(Protocol):
    """The suggested replies' hook (A83), which answers off the app's socket: a suggestion takes
    a device's time and a model's."""

    async def handle_app_frame(self, connection: AppConnection, frame: Frame) -> None: ...

    def on_app_detached(self, connection: AppConnection) -> None: ...

    async def on_device_online(self, device_id: str, reported: Collection[str]) -> None: ...


@dataclass
class _Pending:
    device_id: str
    connection_id: str
    #: The frame type that was forwarded; ``device.update`` moves the device on an accepted reply.
    kind: str = ""
    #: A38: the terminal a ``terminal.*`` request named, so an accepted ``terminal.close`` is
    #: forgotten by the id the request carried rather than by one the reply does not repeat.
    terminal_id: str = ""
    #: A39: the session a `session.archive {archived: true}` is closing until the device answers.
    #: What a session reports on its way out is the end of it, not news (A47).
    closing: str = ""
    #: A56: the device connection the frame was written to, so a request left on a link that a
    #: newer one replaced can be told apart from one written to the live link.
    device_connection_id: str = ""
    session_id: str = ""
    #: A60: whether a `session.history` asked for a brief page, which its log line says.
    brief: bool = False
    started: float = field(default_factory=time.monotonic)
    timer: asyncio.Task[None] | None = None


@dataclass
class _GatewayRequest:
    """A request the gateway made on its own account (A9), waiting for the device's reply.

    The frame type travels with it so the reply is acted on where every other reply is — on the
    device's read loop, in frame order — rather than in whatever task happens to be waiting.
    """

    kind: str
    waiter: asyncio.Future[Frame]


@dataclass(frozen=True)
class InternalReply:
    """The reply to ``Hub.request_as``, and whether the device wrote it (A71)."""

    frame: Frame
    #: False for one the gateway made: an ownership refusal, ``device_offline``, a timeout, a
    #: payload it would not forward.
    from_device: bool


@dataclass(frozen=True)
class _Subscribe:
    """A `session.subscribe` that passed its checks, with what its log line needs (A56)."""

    identifier: str
    #: The device that owns the session.
    owner: str
    session_id: str
    since_seq: int | None
    started: float


class _NeedsDevice(Exception):
    """A subscribe only the device can answer, raised where nothing may wait for it (A56)."""


@dataclass(frozen=True)
class _Origin:
    """Whom a forwarded request is for: an app socket, or the gateway acting for an account."""

    id: str
    username: str
    reply: Callable[[Frame], Awaitable[None]]
    #: Read under ``Hub._lock``, in the same block as the device slot, so the two agree.
    alive: Callable[[], bool]
    #: Whether it may leave while its requests wait for an update: they are sent all the same (A86).
    may_leave: bool = False


@dataclass(frozen=True)
class _Request:
    """A request that passed its checks, and the device it is for."""

    origin: _Origin
    identifier: str
    kind: str
    device_id: str
    frame: Frame
    #: When it reached the gateway, on the monotonic clock.
    arrived: float

    @property
    def outgoing(self) -> Frame:
        """The frame as the device receives it."""
        return {**self.frame, "device_id": self.device_id, "from": self.origin.id}

    async def refuse(self, code: str, message: str) -> None:
        await self.origin.reply(error_reply(self.identifier, code, message))


@dataclass
class _Grace:
    """A device whose link dropped, still reported online while it might come back (A13)."""

    #: Set when the grace resolves, whichever way: a replacement connection arrived, or the
    #: period ran out. A request parked on it re-reads the device slot and learns which.
    resolved: asyncio.Event
    #: How long it lasts: the offline grace, or the longer one an update or a restart earns (A56).
    seconds: float
    timer: asyncio.Task[None] | None = None


@dataclass
class _Pairing:
    code: str
    created_at: float
    #: The account that minted the code. Its progress is nobody else's business (A24).
    username: str = ""
    device_id: str = ""
    steps: set[str] = field(default_factory=set)


class Hub:
    def __init__(
        self,
        index: SessionIndex,
        device_store: DeviceStore,
        *,
        on_session_transition: TransitionHook | None = None,
        on_session_resume: ResumeHook | None = None,
        on_badge_change: BadgeHook | None = None,
        request_timeout: float = REQUEST_TIMEOUT_SECONDS,
        fetch_timeout: float = FETCH_SECONDS,
        catch_up_budget: float = CATCH_UP_SECONDS,
        offline_grace: float = OFFLINE_GRACE_SECONDS,
        orphan_grace: float = ORPHAN_GRACE_SECONDS,
        update_grace: float = UPDATE_GRACE_SECONDS,
        restart_grace: float = RESTART_GRACE_SECONDS,
        update_timeout: float = UPDATE_TIMEOUT_SECONDS,
        update_retry: float = UPDATE_RETRY_SECONDS,
        update_quiet: float = UPDATE_QUIET_SECONDS,
        update_soon: float = UPDATE_SOON_SECONDS,
        update_patience: float = UPDATE_PATIENCE_SECONDS,
        update_hold: float = HOLD_SECONDS,
        update_brief_hold: float = BRIEF_HOLD_SECONDS,
        served_build: Callable[[], str | None] | None = None,
    ) -> None:
        #: The task board's hooks, when this gateway keeps boards (A62).
        self.board: BoardHooks | None = None
        #: The suggested replies' hook, when this gateway suggests any (A83).
        self.suggestions: SuggestionHooks | None = None
        #: A71: told of every summary the gateway indexes, on the device's read loop, so they must
        #: only touch memory. The MCP connector's ``wait_for_session`` listens here, and the
        #: suggested replies (A83), whose answers end where a conversation goes on.
        self.session_listeners: list[Callable[[IndexedSession], None]] = []
        #: A74: told of every session that leaves the gateway, by its id, under the same rule.
        self.session_drop_listeners: list[Callable[[str], None]] = []
        self.index = index
        self.device_store = device_store
        self.request_timeout = request_timeout
        self.fetch_timeout = fetch_timeout
        self.catch_up_budget = catch_up_budget
        self.offline_grace = offline_grace
        self.orphan_grace = orphan_grace
        self.update_grace = update_grace
        self.restart_grace = restart_grace
        self.update_timeout = update_timeout
        self._on_session_transition = on_session_transition
        self._on_session_resume = on_session_resume
        self._on_badge_change = on_badge_change
        self._devices: dict[str, DeviceConnection] = {}
        self._apps: dict[str, AppConnection] = {}
        self._buffers: dict[str, ReplayBuffer] = {}
        self._owners: dict[str, str] = {}
        #: device id → the account that enrolled it, so a frame is published to that account only.
        self._device_owners: dict[str, str] = {}
        self._queues: dict[str, Frame] = {}
        self._pending: dict[tuple[str, str], _Pending] = {}
        self._gateway_pending: dict[str, _GatewayRequest] = {}
        #: Internal requesters (``request_as``) waiting for a reply, by origin id. The flag says
        #: whether the device wrote the reply or the gateway made it (A71).
        self._sinks: dict[str, Callable[[Frame, bool], Awaitable[None]]] = {}
        #: A73: the line under each session's title, read from the events published here and laid
        #: over every session an app is sent.
        self.activity = ActivityFeed(self.broadcast_user)
        #: A56: what a device's hello fetches from it for the apps that are behind, and the live
        #: events of a session that wait while it does.
        self._catchups = CatchUps(
            CatchUpHost(
                ask=self._ask_device,
                publish=self._publish_event,
                apps=lambda: self._apps.values(),
                buffers=self._buffers,
                session_owner=self._owners.get,
                owner_of=self._owner_of,
                device_account=lambda device_id: self._device_owners.get(device_id, ""),
                missed=self.activity.forget_missed,
                caught_up=self.activity.on_caught_up,
                timeout=lambda: self.fetch_timeout,
                budget=lambda: max(self.catch_up_budget, self.fetch_timeout),
            )
        )
        self._notifications: set[asyncio.Task[None]] = set()
        #: A56: the timers of requests left on a replaced link, which end with the shutdown, and
        #: by device the newest link whose timer counts: an earlier link's runs out unheeded.
        self._orphan_timers: set[asyncio.Task[None]] = set()
        self._orphan_links: dict[str, str] = {}
        self._grace: dict[str, _Grace] = {}
        self._updates: dict[str, asyncio.Task[None]] = {}
        #: A86: what starts work waits here while its device is asked to update, or updates.
        self._holds = UpdateHolds(update_hold, update_brief_hold)
        #: Messages the person has confirmed by voice, which outlive the call (A86).
        self._confirmed: set[asyncio.Task[InternalReply]] = set()
        self._pairings: dict[str, _Pairing] = {}
        #: A38: which app connection each open terminal streams to.
        self._terminals = TerminalRoutes()
        self._budget = ByteBudget()
        self._pieces = ByteBudget(GATEWAY_PIECE_BYTES, threshold=0)
        self._lock = asyncio.Lock()
        self._send_lock = asyncio.Lock()
        self._heartbeat: asyncio.Task[None] | None = None
        # A36. A gateway with no wheel to serve has nothing to bring a device to, so a hub built
        # without one simply never asks.
        self._auto_update = AutoUpdate(
            DeviceUpdates(
                ask=self._ask_device,
                connection=self._device_connection,
                record=self.device_store.get,
            ),
            served_build=served_build if served_build is not None else lambda: None,
            pace=UpdatePace(
                retry=update_retry,
                quiet=update_quiet,
                soon=update_soon,
                patience=update_patience,
            ),
        )

    # ---- lifecycle ----

    async def start(self) -> None:
        if self._heartbeat is None:
            self._heartbeat = asyncio.create_task(self._heartbeat_loop())
        await self._clear_closed_marks()
        await self._begin_restart_graces()

    async def stop(self) -> None:
        await self._record_online_devices()
        if self._heartbeat is not None:
            self._heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._heartbeat
            self._heartbeat = None
        self._catchups.stop()
        self.activity.stop()
        for timer in list(self._orphan_timers):
            timer.cancel()
        self._orphan_timers.clear()
        self._orphan_links.clear()
        for app in self._apps.values():
            app.cancel_subscribing()
        for device_id in list(self._grace):
            self._end_grace(device_id)
        for device_id in list(self._updates):
            self._cancel_update_timer(device_id)
        self._auto_update.stop()
        self._holds.stop()
        for sending in self._confirmed:
            sending.cancel()
        await self._drain_notifications()
        for waiting in self._gateway_pending.values():
            waiting.waiter.cancel()
        self._gateway_pending.clear()
        for pending in list(self._pending.values()):
            if pending.timer is not None:
                pending.timer.cancel()
        self._pending.clear()
        self._sinks.clear()
        for connection in [*self._devices.values(), *self._apps.values()]:
            await connection.stop(code=1001, reason="gateway shutting down")
        self._devices.clear()
        self._apps.clear()

    async def _record_online_devices(self) -> None:
        """Note which devices the apps were told are online, before anything is closed (A56).

        The process that follows holds them through their reconnect. A store that cannot be
        written costs it that, and must not cost this shutdown the rest of its work.
        """
        try:
            await self.device_store.record_stop([*self._devices, *self._grace])
        except Exception:
            log.exception("could not record the devices that were online")

    async def _drain_notifications(self) -> None:
        """Let the pushes already in flight finish, rather than dropping a notification.

        A vendor that has stopped answering must not hold the shutdown open, so whatever is still
        running when the grace period ends is cancelled.
        """
        pending = list(self._notifications)
        if pending:
            _, unfinished = await asyncio.wait(pending, timeout=TRANSITION_DRAIN_SECONDS)
            for task in unfinished:
                task.cancel()
        self._notifications.clear()

    def device_online(self, device_id: str) -> bool:
        """True while the device holds its slot, and through the A13 grace period after it drops."""
        return device_id in self._devices or device_id in self._grace

    def online_device_ids(self) -> list[str]:
        return sorted(self._devices)

    def latency_for(self, device_id: str) -> int | None:
        connection = self._devices.get(device_id)
        return connection.latency_ms if connection is not None else None

    def agents_for(self, device_id: str) -> list[dict[str, Any]]:
        connection = self._devices.get(device_id)
        return list(connection.agents) if connection is not None else []

    @property
    def app_count(self) -> int:
        return len(self._apps)

    # ---- device side ----

    async def attach_device(self, connection: DeviceConnection, *, updating: bool = False) -> None:
        """Claim the device's single slot, closing any previous connection.

        ``updating`` is what its hello says: it is in the middle of an update it accepted (A86).
        """
        await self.device_owner(connection.device_id)
        async with self._send_lock, self._lock:
            previous = self._devices.get(connection.device_id)
            self._devices[connection.device_id] = connection
        # A13: a replacement inside the grace period ends it without a word to the apps, which
        # never saw the device leave, and releases whatever requests were parked waiting for it.
        reconnected = self._end_grace(connection.device_id)
        # A86: so is what an update held back, all of it behind the `hello_ack`. While the update
        # goes on it waits on, and what was parked and starts work joins it.
        if updating:
            self._holds.begin_install(connection.device_id)
        else:
            self._holds.end(connection.device_id)
        self._fail_orphans_later(connection)
        if previous is not None and previous is not connection:
            # What it was asked for will never arrive, and must not hold up the new connection's.
            self._catchups.supersede(previous)
            await previous.stop(code=CLOSE_DEVICE_REPLACED, reason=DEVICE_REPLACED_CLOSE_REASON)
        log.info("device connected", device_id=connection.device_id, within_grace=reconnected)

    def _fail_orphans_later(self, connection: DeviceConnection) -> None:
        """Give what was written to an older link a while to be answered on this one (A56).

        A device that kept running answers a request it was working on over whatever link is
        current, so a slow one, a `session.create` above all, still succeeds across a link flap.
        What is still unanswered ``orphan_grace`` seconds after the device could first answer on
        this link is answered `timeout`, which is soon enough that nobody waits out the 60 s. A
        link that is replaced in its turn hands what it was waiting on to the next, which has the
        whole grace: every request of the device that is not on this link is counted here.
        """
        orphans = [
            (key, item)
            for key, item in self._pending.items()
            if item.device_id == connection.device_id and item.device_connection_id != connection.id
        ]
        if not orphans:
            self._orphan_links.pop(connection.device_id, None)
            return
        self._orphan_links[connection.device_id] = connection.id
        timer = asyncio.create_task(self._fail_orphans_after_ack(connection, orphans))
        self._orphan_timers.add(timer)
        timer.add_done_callback(self._orphan_timers.discard)

    async def _fail_orphans_after_ack(
        self, connection: DeviceConnection, orphans: list[tuple[tuple[str, str], _Pending]]
    ) -> None:
        try:
            await connection.acknowledged.wait()
            await asyncio.sleep(self.orphan_grace)
            if self._orphan_links.get(connection.device_id) != connection.id:
                return
            for key, pending in orphans:
                # A request sent again with the same id is a new entry, which is not the orphan.
                if self._pending.get(key) is pending:
                    await self._fail_orphan(key, pending)
        finally:
            if self._orphan_links.get(connection.device_id) == connection.id:
                del self._orphan_links[connection.device_id]

    async def _fail_orphan(self, key: tuple[str, str], pending: _Pending) -> None:
        self._close_pending(key)
        log.info(
            "request orphaned by a device reconnect",
            device_id=pending.device_id,
            session_id=pending.session_id,
            kind=pending.kind,
            ms=int((time.monotonic() - pending.started) * 1000),
            outcome=ERROR_TIMEOUT,
        )
        await self._deliver(
            key[0], error_reply(key[1], ERROR_TIMEOUT, "device did not reply in time")
        )

    async def detach_device(self, connection: DeviceConnection) -> None:
        # A36: an attempt belongs to the connection that earned it; the next hello starts over.
        self._auto_update.forget(connection)
        self._catchups.cancel(connection)
        async with self._lock:
            if self._devices.get(connection.device_id) is not connection:
                return
            del self._devices[connection.device_id]
        # A38: the shells were the daemon's children. Whatever survives a mere link drop will be
        # detached again by the first output frame addressed to a connection that cannot take it.
        self._terminals.release_device(connection.device_id)
        code = connection.close_code
        log.info("device disconnected", device_id=connection.device_id, close_code=code)
        if code in IMMEDIATE_OFFLINE_CLOSES:
            await self._report_offline(connection.device_id)
            return
        self._holds.lose_link(connection.device_id)
        self._begin_grace(connection.device_id, self._grace_seconds(connection.device_id))

    def _grace_seconds(self, device_id: str) -> float:
        """How long a dropped link is waited for: longer while an update that was asked for runs."""
        return self.update_grace if device_id in self._updates else self.offline_grace

    async def _begin_restart_graces(self) -> None:
        """Hold the devices that were online when the previous process stopped (A56).

        Every one of them is reconnecting, and for the seconds that takes the apps would otherwise
        be told each is offline and the requests made in the meantime would fail. A device that is
        updating gets the update's longer grace, because its restart comes on top of the gateway's.
        """
        try:
            for device_id in await self.device_store.take_stopped(within=RESTART_WINDOW_SECONDS):
                await self._begin_restart_grace(device_id)
        except Exception:
            # A start that cannot read the record is a cold start, which is what it was before.
            log.exception("could not hold the devices that were online at the last stop")

    async def _begin_restart_grace(self, device_id: str) -> None:
        if device_id in self._devices or device_id in self._grace:
            return
        record = await self.device_store.get(device_id)
        seconds = self.restart_grace
        if record is not None and record.update_state == UPDATE_RUNNING:
            seconds = max(seconds, self.update_grace)
            # A86: what starts work waits for it, as it did before this gateway restarted.
            self._holds.begin_install(device_id)
        self._begin_grace(device_id, seconds)

    def _begin_grace(self, device_id: str, seconds: float) -> None:
        """Hold a dropped device online for a grace period (A13)."""
        self._end_grace(device_id)
        grace = _Grace(resolved=asyncio.Event(), seconds=seconds)
        grace.timer = asyncio.create_task(self._expire_grace(device_id, grace))
        self._grace[device_id] = grace

    def _end_grace(self, device_id: str) -> bool:
        """Drop a device's grace without reporting anything. True when one was running."""
        grace = self._grace.pop(device_id, None)
        if grace is None:
            return False
        if grace.timer is not None:
            grace.timer.cancel()
        grace.resolved.set()
        return True

    async def _expire_grace(self, device_id: str, grace: _Grace) -> None:
        try:
            await asyncio.sleep(grace.seconds)
        except asyncio.CancelledError:
            return
        if self._grace.get(device_id) is not grace:
            return
        del self._grace[device_id]
        # Released before the broadcast, so a parked request is answered without also waiting for
        # every app socket to take the frame.
        grace.resolved.set()
        log.info("device offline: no reconnect within the grace period", device_id=device_id)
        await self._report_offline(device_id)

    async def _report_offline(self, device_id: str) -> None:
        self._holds.end(device_id)
        await self._fail_pending_for_device(device_id, ERROR_DEVICE_OFFLINE)
        record = await self.device_store.get(device_id)
        if record is not None:
            await self.broadcast_user(
                record.username,
                {
                    "type": "device.updated",
                    "device": device_view(record, online=False, latency_ms=None),
                },
            )

    async def _await_device(self, device_id: str) -> None:
        """Hold a request while its device is inside the grace period (A13, §2.5).

        A link that dropped is not an offline device, so a message sent in the seconds around a
        reconnect waits for the replacement connection rather than being refused. The wait is
        bounded by the period itself: when it ends without one, the caller re-reads the slot,
        finds it empty and answers ``device_offline`` as before.
        """
        if device_id in self._devices:
            return
        grace = self._grace.get(device_id)
        if grace is None:
            return
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(grace.resolved.wait(), timeout=grace.seconds)

    async def disconnect_device(
        self, device_id: str, *, reason: str, code: int = CLOSE_UNAUTHORIZED
    ) -> bool:
        """Close a device's socket because its credential is gone (A4: 4401, do not retry).

        A disabled account is the other case: the token is still genuine and the device must not
        treat the close as a reason to re-enrol, so that one closes with 4403 (A24).
        """
        # An explicit removal is not a transient drop: end any grace so nothing later reports
        # this device as merely offline, and release requests parked on it (A13) or held for its
        # update (A86).
        self._end_grace(device_id)
        async with self._lock:
            connection = self._devices.get(device_id)
        if connection is not None:
            await connection.stop(code=code, reason=reason)
        self._holds.end(device_id)
        return connection is not None

    async def handle_device_hello(self, connection: DeviceConnection, frame: Frame) -> bool:
        """Apply a device hello. Returns False when the frame is unusable."""
        if int_field(frame, "protocol") != PROTOCOL_VERSION:
            return False
        connection.hello = frame
        connection.agents = _agent_list(frame.get("agents"))
        # A50: `name` is what the device calls itself, and it is not applied. Enrolment names the
        # device and only a rename changes it, so a reconnect never undoes what a person chose.
        await self.device_store.describe(
            connection.device_id,
            agents=connection.agents,
            platform=text_field(frame, "platform"),
            hostname=text_field(frame, "hostname"),
            arch=text_field(frame, "arch"),
            client_version=text_field(frame, "client_version"),
            # A38. Absent means a client older than the amendment, which is not the same as a
            # client that offers no shell, so the `Device` keeps the field out rather than false.
            terminal=bool_field(frame, "terminal"),
            files=bool_field(frame, "files"),
            uploads=bool_field(frame, "uploads"),
        )
        # A22: the device that comes back is the outcome of any update it was asked for, so the
        # build it announces lands before the apps are told anything about it. One that came back in
        # the middle of its update says so (A86), and the update goes on.
        updating = bool_field(frame, "updating") is True
        if not updating:
            self._cancel_update_timer(connection.device_id)
        client_build = text_field(frame, "client_build") or None
        await self.device_store.record_build(connection.device_id, client_build)
        if updating:
            await self._continue_update(connection.device_id)
        await self.device_store.touch(connection.device_id)
        sessions = frame.get("sessions")
        summaries = (
            [item for item in sessions if isinstance(item, dict)]
            if isinstance(sessions, list)
            else []
        )
        known: dict[str, int] = {}
        for summary in summaries:
            before = await self._store_session(connection.device_id, summary)
            if before is not None:
                known[text_field(summary, "session_id")] = before
        await self._announce_device(connection)
        # A36: a device behind the served wheel is brought to it without anyone pressing Update.
        self._auto_update.on_hello(
            connection,
            client_build,
            summaries,
            tells=bool_field(frame, "update_notify") is True,
        )
        self._catchups.start(connection, summaries, known)
        self.activity.on_device_hello(
            summaries, fetching=lambda session_id: self._catchups.held(session_id) is not None
        )
        if self.board is not None:
            self.board.on_device_online(connection.device_id)
        if self.suggestions is not None:
            reported = {text_field(summary, "session_id") for summary in summaries}
            await self.suggestions.on_device_online(connection.device_id, reported)
        await self._advance_pairing(connection.device_id, "online")
        if has_available_agent(connection.agents):
            await self._advance_pairing(connection.device_id, "agents")
        return True

    async def device_ready(self, device_id: str) -> bool:
        """Whether the device is connected, once its A13 grace is over one way or the other."""
        await self._await_device(device_id)
        return self._connected_device(device_id) is not None

    async def ask_device(self, device_id: str, request: Frame, timeout: float) -> Frame | None:
        """Ask a device something on the gateway's own account (A9, A62).

        As a forwarded request would be, it waits through the device's A13 grace. The reply, or
        ``None`` when the device is offline, does not answer in time, or the link fails.
        """
        await self._await_device(device_id)
        connection = self._connected_device(device_id)
        if connection is None:
            return None
        return await self._ask_device(connection, request, timeout)

    async def _ask_device(
        self, connection: DeviceConnection, request: Frame, timeout: float | None = None
    ) -> Frame | None:
        """Send a gateway-originated request and wait for the device's reply."""
        kind = frame_type(request)
        # A UUID, not a bare hex string: every request id on the wire is one (§6.3 `RequestBase`),
        # and a device validating what it receives would refuse the gateway's own requests.
        identifier = str(uuid.uuid4())
        waiter: asyncio.Future[Frame] = asyncio.get_running_loop().create_future()
        self._gateway_pending[identifier] = _GatewayRequest(kind=kind, waiter=waiter)
        frame = {
            **request,
            "id": identifier,
            "from": GATEWAY_ORIGIN_ID,
            "device_id": connection.device_id,
        }
        try:
            async with self._send_lock:
                await connection.send(frame)
                if kind == DEVICE_UPDATE:
                    self._holds.begin_ask(connection.device_id, (GATEWAY_ORIGIN_ID, identifier))
            return await asyncio.wait_for(
                waiter, timeout=self.request_timeout if timeout is None else timeout
            )
        except (SlowClientError, ConnectionError):
            log.warning(
                "gateway request could not be sent", device_id=connection.device_id, kind=kind
            )
            return None
        except TimeoutError:
            log.warning("gateway request timed out", device_id=connection.device_id, kind=kind)
            return None
        except asyncio.CancelledError:
            # The shutdown cancels the request, which nobody will answer, and the wait ends. A task
            # that is itself being cancelled (a subscriber who left, a link that dropped) is
            # cancelled, not answered `None`.
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                raise
            log.warning("gateway request was cancelled", device_id=connection.device_id, kind=kind)
            return None
        finally:
            self._gateway_pending.pop(identifier, None)
            if kind == DEVICE_UPDATE:
                self._holds.end_ask(connection.device_id, (GATEWAY_ORIGIN_ID, identifier))

    async def handle_device_frame(
        self, connection: DeviceConnection, frame: Frame, *, size: int = 0
    ) -> None:
        """One frame a device sent; `size` is the length of its text, which a log line may say."""
        kind = frame_type(frame)
        if kind == "pong":
            connection.note_pong()
            return
        if kind == "reply":
            await self._route_reply(connection, frame, size)
            return
        if kind not in DEVICE_PUSH_TYPES:
            log.debug("unknown device frame dropped", device_id=connection.device_id, kind=kind)
            return
        if kind in TERMINAL_PUSH_TYPES:
            await self._route_terminal(connection, kind, frame)
        elif kind == "session.event":
            await self._handle_session_event(connection, frame)
        elif kind == "session.updated":
            summary = object_field(frame, "session")
            if summary is not None:
                await self._store_session(connection.device_id, summary)
        elif kind == "session.removed":
            session_id = text_field(frame, "session_id")
            if session_id:
                await self._forget_session(connection.device_id, session_id)
        elif kind == "agents.updated":
            connection.agents = _agent_list(frame.get("agents"))
            await self.device_store.describe(connection.device_id, agents=connection.agents)
            await self._announce_device(connection)
            if has_available_agent(connection.agents):
                await self._advance_pairing(connection.device_id, "agents")
        elif kind == DEVICE_UPDATE_FAILED:
            await self._fail_update(
                connection.device_id, text_field(frame, "message") or "the update did not complete"
            )
        elif kind == DEVICE_UPDATE_READY:
            self._auto_update.on_ready(connection)

    # ---- client updates (A22, A36) ----

    async def _begin_update(self, device_id: str) -> None:
        """The device accepted ``device.update``: it is away until it returns, or until it fails.

        Whoever asked — the gateway itself or an app's Retry — an update that starts clears the
        build remembered from the last one that failed, so a wheel is worth trying again (A36).
        """
        self._holds.begin_install(device_id)
        await self.device_store.set_update(device_id, UPDATE_RUNNING)
        await self._announce_stored_device(device_id)
        self._arm_update_timer(device_id)

    async def _continue_update(self, device_id: str) -> None:
        """The device's link dropped while it installs, and it is back before it is done (A86).

        The update keeps the time it has left. To a gateway that has restarted it begins here.
        """
        await self.device_store.set_update(device_id, UPDATE_RUNNING)
        if device_id not in self._updates:
            self._arm_update_timer(device_id)

    async def _fail_update(self, device_id: str, message: str) -> None:
        self._cancel_update_timer(device_id)
        self._holds.end_install(device_id)
        await self.device_store.set_update(
            device_id, UPDATE_FAILED, message, failed_build=self._auto_update.served_build()
        )
        await self._announce_stored_device(device_id)

    def _arm_update_timer(self, device_id: str) -> None:
        self._cancel_update_timer(device_id)
        self._updates[device_id] = asyncio.create_task(self._expire_update(device_id))

    def _cancel_update_timer(self, device_id: str) -> None:
        timer = self._updates.pop(device_id, None)
        if timer is not None:
            timer.cancel()

    async def _expire_update(self, device_id: str) -> None:
        try:
            await asyncio.sleep(self.update_timeout)
        except asyncio.CancelledError:
            return
        self._updates.pop(device_id, None)
        self._holds.end_install(device_id)
        record = await self.device_store.get(device_id)
        if record is None or record.update_state != UPDATE_RUNNING:
            return
        log.warning("client update did not complete", device_id=device_id)
        await self.device_store.set_update(
            device_id,
            UPDATE_FAILED,
            UPDATE_TIMEOUT_MESSAGE,
            failed_build=self._auto_update.served_build(),
        )
        await self._announce_stored_device(device_id)

    def _device_connection(self, device_id: str) -> DeviceConnection | None:
        return self._devices.get(device_id)

    # ---- terminals (A38, §7.3) ----

    async def _route_terminal(self, device: DeviceConnection, kind: str, frame: Frame) -> None:
        """Hand one terminal frame to the connection that holds it, and to nobody else.

        A terminal is one person's view: the frame goes to the socket ``to`` names, with ``to``
        stripped and the device identity the token proved put in its place, and only when that
        socket signed in as the account that owns the machine. Nothing here reads ``data``; the
        gateway relays bytes and never looks at them or logs them.
        """
        terminal_id = text_field(frame, "terminal_id")
        target = text_field(frame, "to")
        if not terminal_id or not target:
            return
        gone = kind == TERMINAL_EXITED
        async with self._lock:
            connection = self._apps.get(target)
        owner = await self.device_owner(device.device_id)
        if connection is None or not owner or connection.username != owner:
            if gone:
                self._terminals.release(device.device_id, terminal_id)
            else:
                self._detach_terminal(device, terminal_id)
            return
        if gone:
            self._terminals.release(device.device_id, terminal_id)
        outgoing = {key: value for key, value in frame.items() if key != "to"}
        outgoing["device_id"] = device.device_id
        await self._send_app(connection, outgoing)

    def _detach_terminal(self, device: DeviceConnection, terminal_id: str) -> None:
        """Tell the device to stop streaming a terminal nobody is holding (§7.3).

        Once per terminal, not once per frame: a shell that keeps printing after its app socket
        closed would otherwise become one gateway request per 16 ms of output. Off the read loop
        as a task, because the request waits for the device's reply and that loop dispatches one
        frame at a time.
        """
        if not self._terminals.note_detached(device.device_id, terminal_id):
            return
        self._spawn_notification(self._run_detach(device, terminal_id))

    async def _run_detach(self, device: DeviceConnection, terminal_id: str) -> None:
        reply = await self._ask_device(
            device, {"type": TERMINAL_DETACH, "terminal_id": terminal_id}
        )
        if reply is None or reply.get("ok") is not True:
            log.info("terminal detach was not acknowledged", device_id=device.device_id)

    async def _detach_terminals_of(self, connection: AppConnection) -> None:
        """An app socket closed: its shells run on, detached, for the device's ten minutes."""
        for device_id, terminal_id in self._terminals.release_connection(connection.id):
            device = self._devices.get(device_id)
            if device is None:
                self._terminals.release(device_id, terminal_id)
                continue
            self._detach_terminal(device, terminal_id)

    def _note_terminal_reply(self, device_id: str, pending: _Pending, frame: Frame) -> str:
        """Read a terminal's holder out of the device's answer, or forget a closed one.

        ``open`` and ``attach`` are the only two frames that say who receives a terminal's
        output, and an `attach` from another socket of the same account simply moves it here.
        Returns the terminal now held, so a reply for a socket that has since closed can be
        undone by the caller.
        """
        if frame.get("ok") is not True:
            return ""
        if pending.kind in (TERMINAL_OPEN, TERMINAL_ATTACH):
            result = object_field(frame, "result") or {}
            terminal_id = text_field(result, "terminal_id") or pending.terminal_id
            if terminal_id:
                self._terminals.hold(device_id, terminal_id, pending.connection_id)
            return terminal_id
        if pending.kind == TERMINAL_CLOSE and pending.terminal_id:
            self._terminals.release(device_id, pending.terminal_id)
        return ""

    # ---- app side ----

    async def attach_app(self, connection: AppConnection) -> None:
        """Take one app socket, closing this account's oldest if it is already at the cap.

        Nothing else bounds them: the upgrade is not rate limited, every socket costs a queue and
        a sender task, and `broadcast_user` and `_publish_event` walk them all for every device
        update and every session event, so one account's sockets are everybody's fan-out cost.
        """
        async with self._lock:
            self._apps[connection.id] = connection
            mine = [item for item in self._apps.values() if item.username == connection.username]
            surplus = mine[: max(0, len(mine) - MAX_APPS_PER_USER)]
            for stale in surplus:
                del self._apps[stale.id]
        for stale in surplus:
            log.info(
                "app socket replaced: account at the connection cap",
                connection=stale.id,
                cap=MAX_APPS_PER_USER,
            )
            await stale.stop(code=CLOSE_TOO_MANY_APPS, reason=APP_REPLACED_CLOSE_REASON)

    async def detach_app(self, connection: AppConnection) -> None:
        connection.cancel_subscribing()
        async with self._lock:
            self._apps.pop(connection.id, None)
        if self.board is not None:
            self.board.on_app_detached(connection)
        if self.suggestions is not None:
            self.suggestions.on_app_detached(connection)
        # A close the device is still working on outlives the socket that asked for it: it is what
        # keeps the last words of the session from marking it (A39), whoever is listening. So does
        # an update it was asked for, whose answer says whether the device goes away (A86).
        for key in [
            key
            for key, item in self._pending.items()
            if key[0] == connection.id and not item.closing and item.kind != DEVICE_UPDATE
        ]:
            self._close_pending(key)
        await self._detach_terminals_of(connection)

    async def app_hello_payload(
        self,
        account: UserRecord,
        gateway_version: str,
        *,
        stt: Frame,
        polish: Frame,
        board: Frame,
        suggestions: Frame,
        apps: Frame,
        preferences: Frame,
    ) -> Frame:
        """The first frame of `/ws/app`: this account's devices and their sessions, nothing else."""
        records = await self.device_store.list_for_user(account.username)
        device_ids = []
        devices = []
        for record in records:
            self._remember_owner(record.device_id, record.username)
            device_ids.append(record.device_id)
            devices.append(
                device_view(
                    record,
                    online=self.device_online(record.device_id),
                    latency_ms=self.latency_for(record.device_id),
                )
            )
        return {
            "type": "hello",
            "protocol": PROTOCOL_VERSION,
            "gateway_version": gateway_version,
            "user": user_view(account),
            "devices": devices,
            # Nothing is awaited after this, so the caller sends the lines (A73) as they are now.
            "sessions": self.activity.with_activities(
                account.username, await self.index.list_sessions(device_ids=device_ids)
            ),
            "stt": stt,
            "polish": polish,
            # A62: whether this gateway keeps task boards; absent before it, which means none.
            "board": board,
            # A83: whether it suggests replies; absent before it, which means none.
            "suggestions": suggestions,
            # A31: repeated here so a gateway upgraded under a connected app is caught at the
            # next connection, not only before sign-in.
            "apps": apps,
            # A35: the account's switches, so an app draws them without a second round trip and
            # an app on a gateway that predates them sees none and says so.
            "preferences": preferences,
            "server_time": _now_ms(),
        }

    async def handle_app_frame(self, connection: AppConnection, frame: Frame) -> None:
        kind = frame_type(frame)
        if kind == "pong":
            connection.note_pong()
            return
        connection.note_activity()
        if kind == "session.subscribe":
            await self._handle_subscribe(connection, frame)
            return
        if kind == "session.unsubscribe":
            connection.unsubscribe(text_field(frame, "session_id"))
            return
        if kind == "session.seen":
            await self._handle_seen(connection, frame)
            return
        if kind in BOARD_REQUESTS:
            await self._handle_board(connection, frame)
            return
        if kind == SUGGESTION_GET:
            await self._handle_suggestion(connection, frame)
            return
        if kind in FORWARDED_TYPES:
            await self._forward(connection, frame)
            return
        identifier = request_id(frame)
        if identifier:
            await self._send_app(
                connection, error_reply(identifier, ERROR_BAD_REQUEST, f"unsupported type {kind!r}")
            )
        else:
            log.debug("unknown app frame dropped", kind=kind)

    async def _handle_board(self, connection: AppConnection, frame: Frame) -> None:
        """`board.get` and `board.refresh` are the gateway's to answer, never a device's (A62)."""
        if self.board is None:
            await self._refuse_unsupported(connection, frame, "this gateway keeps no task boards")
            return
        await self.board.handle_app_frame(connection, frame)

    async def _handle_suggestion(self, connection: AppConnection, frame: Frame) -> None:
        """`suggestion.get` is the gateway's to answer as well (A83)."""
        if self.suggestions is None:
            await self._refuse_unsupported(connection, frame, "this gateway suggests no replies")
            return
        await self.suggestions.handle_app_frame(connection, frame)

    async def _refuse_unsupported(
        self, connection: AppConnection, frame: Frame, message: str
    ) -> None:
        identifier = request_id(frame)
        if identifier:
            await self._send_app(connection, error_reply(identifier, ERROR_UNSUPPORTED, message))

    async def send_app(self, connection: AppConnection, frame: Frame) -> None:
        """Send one frame to one app socket, held back like every other (A62's `board.updated`)."""
        await self._send_app(connection, frame)

    async def session_account(self, session_id: str) -> tuple[str, str] | None:
        """The device and the account that own a session, or ``None`` when nobody does (A62)."""
        device_id = await self._owner_of(session_id)
        if device_id is None:
            return None
        username = await self.device_owner(device_id)
        return (device_id, username) if username else None

    def queue_snapshot(self, session_id: str) -> Frame | None:
        """The newest `queue` event the gateway saw for a session (A6), or ``None``."""
        return self._queues.get(session_id)

    async def broadcast_user(self, username: str, frame: Frame) -> None:
        """Publish to one account's sockets. Every device-derived frame goes through here (A24)."""
        if not username:
            return
        async with self._lock:
            connections = [item for item in self._apps.values() if item.username == username]
        for connection in connections:
            await self._send_app(connection, frame)

    async def send_to_devices(self, username: str, frame: Frame) -> None:
        """Publish to every connected device of one account (A35's `preferences` frame).

        Not taken through the send lock: that lock exists to linearise large forwarded payloads
        against slot changes, and holding it for a frame of two fields would put an account's
        switch behind somebody else's attachment upload.
        """
        if not username:
            return
        async with self._lock:
            connections = list(self._devices.values())
        for connection in connections:
            if await self.device_owner(connection.device_id) != username:
                continue
            try:
                await connection.send(frame)
            except (SlowClientError, ConnectionError) as exc:
                log.warning(
                    "frame to device failed",
                    device_id=connection.device_id,
                    kind=frame_type(frame),
                    error=str(exc),
                )
                await self._drop_device(connection)

    async def send_session_as(self, username: str, session_id: str, text: str) -> Frame:
        """Send ``text`` to a session as the account's own app would, and return the reply.

        An app's ``session.send`` with mode ``auto``, through ``request_as``. Used by the live
        assistant for a message the person has confirmed, so it goes out even if the call ends
        while the message waits for the device (A86).
        """
        sending = asyncio.create_task(
            self.request_as(
                username,
                {"type": "session.send", "session_id": session_id, "text": text, "mode": "auto"},
            )
        )
        self._confirmed.add(sending)
        sending.add_done_callback(self._confirmed.discard)
        return (await asyncio.shield(sending)).frame

    async def request_as(self, username: str, request: Frame) -> InternalReply:
        """Forward one request as the account's own app would, and return the reply.

        ``request`` is any forwarded type (``FORWARDED_TYPES``) without its ``id``. The same checks
        and side effects as an app's request through ``_forward_from``, ownership included, but
        with no socket behind it: the reply comes back by an internal id, so no app
        connection is attached, evicted or fanned out to. The answer says whether the device
        wrote the reply or the gateway made it (a refusal, ``device_offline``, a timeout), which the
        MCP connector needs to tell the computer's own words from the gateway's (A71). Used by the
        live assistant and the MCP connector.

        A caller that is cancelled has given up: a request that still waits then is never sent.
        """
        if frame_type(request) not in FORWARDED_TYPES:
            raise ValueError(f"not a forwarded request: {frame_type(request)!r}")
        origin_id = f"internal:{uuid.uuid4().hex}"
        identifier = str(uuid.uuid4())
        waiter: asyncio.Future[InternalReply] = asyncio.get_running_loop().create_future()

        async def reply(frame: Frame, from_device: bool) -> None:
            if not waiter.done():
                waiter.set_result(InternalReply(frame, from_device))

        async def refuse(frame: Frame) -> None:
            await reply(frame, False)

        self._sinks[origin_id] = reply
        frame: Frame = {**request, "id": identifier}
        origin = _Origin(origin_id, username, refuse, lambda: origin_id in self._sinks)
        try:
            held = await self._forward_from(origin, frame)
            if held is not None:
                # The device's time to answer begins when it has the request (A86).
                await held.over.wait()
            return await asyncio.wait_for(
                waiter, timeout=self.request_timeout + REPLY_SLACK_SECONDS
            )
        except TimeoutError:
            made = error_reply(identifier, ERROR_TIMEOUT, "device did not reply in time")
            return InternalReply(made, False)
        finally:
            self._sinks.pop(origin_id, None)
            self._close_pending((origin_id, identifier))

    def session_tail(self, session_id: str, limit: int) -> list[Frame]:
        """The newest ``limit`` buffered events of a session, oldest first (no ownership check)."""
        buffer = self._buffers.get(session_id)
        return [] if buffer is None else buffer.tail(limit)

    # ---- pairing progress ----

    async def pairing_started(self, code: str, username: str) -> None:
        key = normalize_pairing_code(code)
        async with self._lock:
            self._expire_pairings()
            if len(self._pairings) >= MAX_TRACKED_PAIRINGS:
                oldest = min(self._pairings.values(), key=lambda item: item.created_at)
                self._pairings.pop(normalize_pairing_code(oldest.code), None)
            self._pairings[key] = _Pairing(
                code=code, created_at=time.monotonic(), username=username
            )
        await self.broadcast_user(
            username, {"type": "pairing.progress", "code": code, "step": "waiting"}
        )

    async def pairing_cancelled(self, code: str) -> None:
        async with self._lock:
            self._pairings.pop(normalize_pairing_code(code), None)

    async def pairing_enrolled(self, code: str, device_id: str) -> None:
        """A device redeemed ``code``; report progress under the code as it was minted."""
        key = normalize_pairing_code(code)
        owner = await self.device_owner(device_id)
        async with self._lock:
            pairing = self._pairings.get(key)
            if pairing is None:
                pairing = _Pairing(code=code, created_at=time.monotonic())
                self._pairings[key] = pairing
            pairing.device_id = device_id
            # The enrolled device carries the owner even when the gateway never saw the code
            # minted, which is what a restart between minting and redemption looks like.
            pairing.username = pairing.username or owner
            pairing.steps.add("enrolled")
            display, username = pairing.code, pairing.username
        await self._emit_pairing(display, "enrolled", device_id, username)

    def _expire_pairings(self) -> None:
        cutoff = time.monotonic() - PAIRING_TRACK_SECONDS
        for key in [k for k, item in self._pairings.items() if item.created_at < cutoff]:
            del self._pairings[key]

    async def _advance_pairing(self, device_id: str, step: str) -> None:
        async with self._lock:
            self._expire_pairings()
            pairing = next(
                (item for item in self._pairings.values() if item.device_id == device_id), None
            )
            if pairing is None or step in pairing.steps:
                return
            pairing.steps.add(step)
            display, username = pairing.code, pairing.username
            if step == "agents":
                self._pairings.pop(normalize_pairing_code(display), None)
        await self._emit_pairing(display, step, device_id, username)

    async def _emit_pairing(self, code: str, step: str, device_id: str, username: str) -> None:
        frame: Frame = {"type": "pairing.progress", "code": code, "step": step}
        record = await self.device_store.get(device_id)
        if record is not None:
            frame["device"] = device_view(
                record,
                online=self.device_online(device_id),
                latency_ms=self.latency_for(device_id),
            )
        await self.broadcast_user(username or await self.device_owner(device_id), frame)

    # ---- forwarding ----

    async def _forward(self, connection: AppConnection, frame: Frame) -> None:
        await self._forward_from(self._app_origin(connection), frame)

    def _app_origin(self, connection: AppConnection) -> _Origin:
        return _Origin(
            connection.id,
            connection.username,
            partial(self._send_app, connection),
            lambda: self._apps.get(connection.id) is connection,
            may_leave=True,
        )

    async def _forward_from(self, origin: _Origin, frame: Frame) -> HeldRequest | None:
        """Check one request and send it to the device it is for, or answer it.

        One that has to wait for its device's update (A86) is returned.
        """
        request = await self._addressed(origin, frame)
        return None if request is None else await self._send_request(request)

    async def _addressed(self, origin: _Origin, frame: Frame) -> _Request | None:
        """The request and its device once it passed every check, or ``None``: it is answered."""
        arrived = time.monotonic()
        identifier = request_id(frame)
        if not identifier:
            log.debug("forwardable frame without id dropped", kind=frame_type(frame))
            return None
        kind = frame_type(frame)
        oversized = _piece_over_limit(frame) or _attachments_over_limit(frame)
        if oversized is not None:
            await origin.reply(error_reply(identifier, ERROR_TOO_LARGE, oversized))
            return None
        if kind in FORWARDED_BY_DEVICE:
            device_id = text_field(frame, "device_id")
            if not device_id:
                await origin.reply(
                    error_reply(identifier, ERROR_BAD_REQUEST, "device_id is required")
                )
                return None
            if await self.device_owner(device_id) != origin.username:
                await origin.reply(error_reply(identifier, ERROR_NOT_FOUND, "unknown device"))
                return None
        else:
            session_id = text_field(frame, "session_id")
            # Only the owning device is needed to route, and that is in memory: reading the whole
            # summary back from SQLite would put a disk read in front of every message an app sends.
            owner = await self._owner_of(session_id) if session_id else None
            if owner is None or await self.device_owner(owner) != origin.username:
                await origin.reply(error_reply(identifier, ERROR_NOT_FOUND, "unknown session"))
                return None
            device_id = owner
        return _Request(origin, identifier, kind, device_id, frame, arrived)

    async def _send_request(self, request: _Request) -> HeldRequest | None:
        """Send a request to its device, answer it, or let it wait for the device's update (A86)."""
        # Outside the send lock: a device inside its grace period is waited for, and holding the
        # lock across that would stall every other device's forwarding for the whole period. A piece
        # of a file is not: the app asks for it again by itself (A78), and what the person does
        # meanwhile on the same socket would wait behind it. What an update holds back waits for the
        # link in its line.
        if request.kind != DEVICE_UPLOAD and not self._is_held(request):
            await self._await_device(request.device_id)
        async with self._send_lock:
            device, still_connected = await self._ends_of(request)
            if not still_connected:
                return None
            # Under the lock an update is asked for too, so nothing slips in behind the question.
            if self._is_held(request):
                return await self._hold(request)
            await self._pass_on(device, request)
        return None

    def _is_held(self, request: _Request) -> bool:
        return request.kind in STARTS_WORK and self._holds.keeps(request.device_id)

    async def _ends_of(self, request: _Request) -> tuple[DeviceConnection | None, bool]:
        """The device a request is for, and whether whoever asked is still there."""
        async with self._lock:
            return self._devices.get(request.device_id), request.origin.alive()

    async def _hold(self, request: _Request) -> HeldRequest | None:
        """Put a request in line to wait for its device's update, if there is room (A86)."""
        frame = request.frame
        held = HeldRequest(
            account=request.origin.username,
            size=queued_size(encode(frame)),
            session_id=(
                text_field(frame, "session_id") if request.kind in FORWARDED_BY_SESSION else ""
            ),
            arrived=request.arrived,
            brief=request.kind in BRIEFLY_HELD,
            send=partial(self._send_held, request),
            refuse=request.refuse,
        )
        if self._holds.add(request.device_id, held):
            return held
        await request.refuse(ERROR_AGENT_UNAVAILABLE, UPDATING_MESSAGE)
        return None

    async def _send_held(self, request: _Request, held: HeldRequest) -> bool:
        """Send on what waited for its device's update (A86). False when it has to wait on."""
        async with self._send_lock:
            device, still_connected = await self._ends_of(request)
            # The person sent it, and no app sends anything again by itself, so it goes out although
            # its app has left since. A terminal is for the app that opens it and for nobody else.
            wanted = still_connected or (request.origin.may_leave and request.kind != TERMINAL_OPEN)
            if held.over.is_set() or not wanted:
                return True
            if self._holds.blocks(request.device_id, held):
                return False
            await self._pass_on(device, request)
        return True

    async def _pass_on(self, device: DeviceConnection | None, request: _Request) -> None:
        """Queue a request for its device, or answer that it cannot be. Under the send lock."""
        kind, frame = request.kind, request.frame
        if device is None:
            await request.refuse(ERROR_DEVICE_OFFLINE, "device is not connected")
            return
        release = self._claim_room(device, kind, _payload_bytes(frame))
        if release is None:
            await request.origin.reply(_no_room(request.identifier, kind))
            return
        try:
            # The connection owns the release from here: it gives the budget back when the
            # frame is written, dropped with the queue, or refused for want of room.
            await device.send(request.outgoing, release=release)
        except (SlowClientError, ConnectionError) as exc:
            log.warning("forward to device failed", device_id=request.device_id, error=str(exc))
            await self._drop_device(device)
            await request.refuse(ERROR_DEVICE_OFFLINE, "device link broken")
            return
        closing = _session_being_closed(frame)
        self._track_pending(
            request.identifier,
            _Pending(
                device_id=request.device_id,
                connection_id=request.origin.id,
                kind=kind,
                terminal_id=text_field(frame, "terminal_id"),
                closing=closing,
                device_connection_id=device.id,
                session_id=text_field(frame, "session_id"),
                brief=frame.get("brief") is True,
            ),
        )
        if closing:
            await self._refuse_held(request.device_id, closing)

    async def _refuse_held(self, device_id: str, session_id: str) -> None:
        """A session is being closed: what an update holds back for it is never sent (A86)."""
        for held in self._holds.take(device_id, session_id):
            await held.refuse(ERROR_CONFLICT, SESSION_CLOSED_MESSAGE)

    def _claim_room(
        self, device: DeviceConnection, kind: str, payload: int
    ) -> Callable[[], None] | None:
        """Room for what a frame carries, as the call that gives it back; None if there is none."""
        if kind == DEVICE_UPLOAD:
            return claim_all((device.pieces, self._pieces), payload)
        release = claim_all((self._budget,), payload)
        if release is None:
            log.warning(
                "large forward refused: no room in the in-flight budget",
                device_id=device.device_id,
                bytes=payload,
                held=self._budget.held,
            )
        return release

    def _track_pending(self, identifier: str, pending: _Pending) -> None:
        key = (pending.connection_id, identifier)
        self._close_pending(key)
        self._pending[key] = pending
        pending.timer = asyncio.create_task(self._expire_pending(key, identifier))
        if pending.kind == DEVICE_UPDATE:
            self._holds.begin_ask(pending.device_id, key)

    def _close_pending(self, key: tuple[str, str]) -> _Pending | None:
        """Stop waiting for a reply, however it ended: answered, given up, or gone with its device.

        Every request leaves through here, so the part a ``device.update`` has in the hold (A86)
        ends with it.
        """
        pending = self._pending.pop(key, None)
        if pending is None:
            return None
        if pending.timer is not None and pending.timer is not asyncio.current_task():
            pending.timer.cancel()
        if pending.kind == DEVICE_UPDATE:
            self._holds.end_ask(pending.device_id, key)
        return pending

    async def _expire_pending(self, key: tuple[str, str], identifier: str) -> None:
        try:
            await asyncio.sleep(self.request_timeout)
        except asyncio.CancelledError:
            return
        if self._close_pending(key) is None:
            return
        await self._deliver(
            key[0], error_reply(identifier, ERROR_TIMEOUT, "device did not reply in time")
        )

    async def _route_reply(self, device: DeviceConnection, frame: Frame, size: int = 0) -> None:
        identifier = request_id(frame)
        target = text_field(frame, "from")
        if not identifier or not target:
            return
        if target == GATEWAY_ORIGIN_ID:
            waiting = self._gateway_pending.pop(identifier, None)
            if waiting is None:
                return
            # The gateway's own `device.update` moves the device exactly as an app's does (A36),
            # and it does so here so that an `update.failed` arriving right behind the acceptance
            # is applied after it, not before.
            if waiting.kind == DEVICE_UPDATE and frame.get("ok") is True:
                await self._begin_update(device.device_id)
            if not waiting.waiter.done():
                waiting.waiter.set_result(frame)
            return
        key = (target, identifier)
        pending = self._pending.get(key)
        if pending is None:
            log.debug("late reply dropped", device_id=device.device_id)
            return
        if pending.device_id != device.device_id:
            # A device answering a request forwarded elsewhere would forge results for a session
            # it does not own. The entry is inspected before it is claimed, so a forged reply
            # cannot consume the request either: the real device can still answer, and the
            # timeout still fires if it never does.
            log.warning("reply from the wrong device dropped", device_id=device.device_id)
            return
        self._close_pending(key)
        if pending.kind == SESSION_HISTORY:
            _log_history(device.device_id, pending, frame, size)
        if pending.kind == DEVICE_UPDATE and frame.get("ok") is True:
            await self._begin_update(device.device_id)
        # A38: an accepted open or attach is where the gateway learns who receives this
        # terminal's output, and an accepted close is where it forgets.
        held = self._note_terminal_reply(device.device_id, pending, frame)
        async with self._lock:
            connection = self._apps.get(target)
        sink = self._sinks.get(target)
        if connection is None and sink is None:
            # The socket that asked for the terminal closed before its reply arrived, so nobody
            # will ever read it: detach now rather than after a first output frame nobody takes.
            if held:
                self._terminals.release(device.device_id, held)
                self._detach_terminal(device, held)
            return
        reply = {key_: value for key_, value in frame.items() if key_ != "from"}
        if pending.kind in SESSION_RESULT_TYPES:
            reply = await self._reply_with_mark(device.device_id, reply)
        if connection is not None:
            await self._send_app(connection, reply)
        elif sink is not None:
            await sink(reply, True)

    async def _deliver(self, origin_id: str, frame: Frame) -> None:
        """Hand a gateway-made frame to whoever the request came from, if they are still there."""
        async with self._lock:
            connection = self._apps.get(origin_id)
        if connection is not None:
            await self._send_app(connection, frame)
            return
        sink = self._sinks.get(origin_id)
        if sink is not None:
            await sink(frame, False)

    async def _fail_pending_for_device(self, device_id: str, code: str) -> None:
        for key in [key for key, item in self._pending.items() if item.device_id == device_id]:
            if self._close_pending(key) is not None:
                await self._deliver(key[0], error_reply(key[1], code, "device is not connected"))

    # ---- subscriptions and events ----

    async def _handle_subscribe(self, connection: AppConnection, frame: Frame) -> None:
        identifier = request_id(frame)
        session_id = text_field(frame, "session_id")
        if not identifier or not session_id:
            if identifier:
                await self._send_app(
                    connection, error_reply(identifier, ERROR_BAD_REQUEST, "session_id is required")
                )
            return
        owner = await self._owner_of(session_id)
        # A session on another account's device is answered exactly as one that does not exist,
        # so a subscribe cannot be used to probe which session ids are real (A24).
        if owner is None or not await self._reaches(connection, owner):
            await self._send_app(
                connection, error_reply(identifier, ERROR_NOT_FOUND, "unknown session")
            )
            return
        request = _Subscribe(
            identifier, owner, session_id, int_field(frame, "since_seq"), time.monotonic()
        )
        if not connection.subscribing.get(session_id):
            try:
                await self._answer_subscribe(connection, request, may_ask=False)
                return
            except _NeedsDevice:
                pass
        # The device may take seconds to answer, and the socket's other frames, a Stop among
        # them, must not wait for it (A56). An earlier subscribe to the session answers first.
        waiting = connection.subscribing.get(session_id, [])
        task = asyncio.create_task(
            self._answer_subscribe_later(connection, request, waiting[-1] if waiting else None)
        )
        connection.await_subscribe(session_id, task)

    async def _answer_subscribe_later(
        self, connection: AppConnection, request: _Subscribe, earlier: asyncio.Task[None] | None
    ) -> None:
        try:
            if earlier is not None:
                await asyncio.wait({earlier})
            await self._answer_subscribe(connection, request, may_ask=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("subscribe failed", session_id=request.session_id)
            await self._send_app(
                connection, error_reply(request.identifier, ERROR_INTERNAL, "subscribe failed")
            )

    async def _answer_subscribe(
        self, connection: AppConnection, request: _Subscribe, *, may_ask: bool
    ) -> None:
        answer = await self._subscription(
            connection, request.session_id, request.since_seq, may_ask=may_ask
        )
        if answer is None:
            await self._send_app(
                connection, error_reply(request.identifier, ERROR_NOT_FOUND, "unknown session")
            )
            return
        result, outcome = answer
        await self._send_app(connection, ok_reply(request.identifier, result))
        if outcome is not None:
            log.info(
                "session subscribed",
                device_id=request.owner,
                session_id=request.session_id,
                since=request.since_seq,
                last_seq=result["session"].get("last_seq"),
                events=len(result["events"]),
                ms=int((time.monotonic() - request.started) * 1000),
                outcome=outcome,
            )

    async def _subscription(
        self, connection: AppConnection, session_id: str, since_seq: int | None, *, may_ask: bool
    ) -> tuple[dict[str, Any], str | None] | None:
        """What a subscribe is answered with, and the outcome worth a log line, if any.

        The buffer answers when it can. When it cannot and the device is connected, the device does
        (A56): the events after the app's cursor, and a `resync` only if they do not fit. Where
        nothing may wait for the device (``may_ask`` false), that is `_NeedsDevice` instead,
        decided on the state this very read found, so a hello that lands meanwhile cannot make the
        read loop wait. The reply is built from what the gateway knows once the device has
        answered, with nothing awaited between reading the index and registering the socket, so a
        device hello that lands in between finds the subscriber already counted.
        """
        stale = connection.take_stale(session_id)
        indexed = await self.index.get(session_id)
        if indexed is None:
            return None
        events, resync = self._replay(session_id, since_seq, indexed)
        outcome = _subscribe_outcome(events, resync, since_seq)
        backfilled = False
        if stale and since_seq is not None:
            events, resync, outcome = [], True, OUTCOME_RESYNC
        elif resync and since_seq is not None:
            device = self._connected_device(indexed.device_id)
            if device is not None:
                if not may_ask:
                    raise _NeedsDevice
                fetched, asked = await self._catchups.fetch_for_subscriber(
                    device, session_id, since_seq
                )
                indexed = await self.index.get(session_id)
                if indexed is None:
                    return None
                if fetched is None:
                    events, resync = self._replay(session_id, since_seq, indexed)
                    outcome = OUTCOME_FETCH_FAILED if resync else OUTCOME_REPLAYED
                else:
                    events, resync = self._catchups.join(session_id, fetched, since_seq), False
                    backfilled = asked
                    outcome = OUTCOME_BACKFILLED if asked else OUTCOME_REPLAYED
        # A subscribe with no cursor pages history itself, up to at least what the index holds,
        # and is owed what follows: the session's `last_seq` stands for its cursor (A56).
        cursor = indexed.last_seq if since_seq is None else max(since_seq, 0)
        if events:
            cursor = int_field(events[-1], "seq") or cursor
        if resync:
            cursor = indexed.last_seq
        elif backfilled:
            cursor = max(cursor, indexed.last_seq)
        connection.subscribe(session_id, cursor)
        result: dict[str, Any] = {
            "session": indexed.summary,
            "events": events,
            "resync": resync,
        }
        queued = self._queues.get(session_id)
        if queued is not None:
            result["queue"] = {"pending": queued.get("pending") or []}
        return result, outcome

    def _replay(
        self, session_id: str, since_seq: int | None, indexed: IndexedSession
    ) -> tuple[list[Frame], bool]:
        """What the replay buffer says for a cursor: the events after it, or that it cannot say."""
        buffer = self._buffers.get(session_id)
        if buffer is None:
            return [], since_seq is not None and since_seq < indexed.last_seq
        return buffer.replay_from(since_seq)

    def _connected_device(self, device_id: str) -> DeviceConnection | None:
        device = self._devices.get(device_id)
        return device if device is not None and not device.closed else None

    async def _claim_session(self, device_id: str, session_id: str) -> bool:
        """True when `device_id` owns `session_id`, claiming it the first time it is seen.

        The binding comes from the device token, never from a frame, and is never rebound: a
        device that announces another machine's session is refused, so it cannot hijack its
        routing, forge its timeline or delete it.
        """
        owner = await self._owner_of(session_id)
        if owner is None:
            self._remember_session_owner(session_id, device_id)
            return True
        if owner == device_id:
            return True
        log.warning(
            "device frame for a session it does not own",
            device_id=device_id,
            owner=owner,
        )
        return False

    async def _owner_of(self, session_id: str) -> str | None:
        """The device that owns a session, from memory whenever this process has seen it.

        Every session the gateway has already routed a frame for is in ``_owners``, so the common
        case answers without a disk read; only one first seen by an earlier process needs one.
        """
        owner = self._owners.get(session_id)
        if owner is not None:
            # Touched, so the coldest entry is the one eviction takes.
            self._owners[session_id] = self._owners.pop(session_id)
            return owner
        owner = await self.index.owner(session_id)
        if owner is not None:
            self._remember_session_owner(session_id, owner)
        return owner

    def _remember_session_owner(self, session_id: str, device_id: str) -> None:
        while len(self._owners) >= MAX_TRACKED_SESSION_OWNERS:
            del self._owners[next(iter(self._owners))]
        self._owners[session_id] = device_id

    def _remember_queue(self, session_id: str, event: Frame) -> None:
        self._queues.pop(session_id, None)
        while len(self._queues) >= MAX_TRACKED_QUEUES:
            del self._queues[next(iter(self._queues))]
        self._queues[session_id] = event

    # ---- account ownership (A24) ----

    async def device_owner(self, device_id: str) -> str:
        """The account a device belongs to, from memory after the first lookup. ``""`` if gone."""
        owner = self._device_owners.get(device_id)
        if owner is not None:
            return owner
        record = await self.device_store.get(device_id)
        if record is None:
            return ""
        self._remember_owner(device_id, record.username)
        return record.username

    def _remember_owner(self, device_id: str, username: str) -> None:
        if device_id in self._device_owners:
            return
        while len(self._device_owners) >= MAX_TRACKED_OWNERS:
            del self._device_owners[next(iter(self._device_owners))]
        self._device_owners[device_id] = username

    async def _reaches(self, connection: AppConnection, device_id: str) -> bool:
        """Whether this socket's account owns the device a request or subscribe named."""
        return await self.device_owner(device_id) == connection.username

    def _buffer_for(self, session_id: str) -> ReplayBuffer:
        buffer = self._buffers.get(session_id)
        if buffer is not None:
            self._buffers[session_id] = self._buffers.pop(session_id)
            return buffer
        while len(self._buffers) >= MAX_REPLAY_BUFFERS:
            coldest, _ = next(iter(self._buffers.items()))
            self._buffers.pop(coldest, None)
            log.info("replay buffer evicted", sessions=len(self._buffers))
        buffer = ReplayBuffer()
        self._buffers[session_id] = buffer
        return buffer

    async def _handle_session_event(self, device: DeviceConnection, frame: Frame) -> None:
        session_id = text_field(frame, "session_id")
        event = object_field(frame, "event")
        if not session_id or event is None:
            return
        if self._devices.get(device.device_id) is not device:
            # A connection that a newer one replaced may still deliver what it had already read.
            # Publishing it would move cursors past events the replacement dropped and leave the
            # replay buffer a hole: the new connection's hello fetches it from the device (A56).
            log.debug("event from a replaced connection dropped", device_id=device.device_id)
            return
        if not await self._claim_session(device.device_id, session_id):
            return
        hold = self._catchups.held(session_id)
        if hold is not None:
            if hold.add(event, frame):
                return
            # Past its bounds: what is held goes out now and the session carries on live.
            await self._catchups.overflow(session_id, hold)
        await self._publish_event(device, session_id, event, frame)

    async def _publish_event(
        self,
        device: DeviceConnection,
        session_id: str,
        event: Frame,
        frame: Frame,
        *,
        known: int | None = None,
        skip: frozenset[AppConnection] = frozenset(),
    ) -> bool:
        """Buffer one event and fan it out. Returns False for a dropped or duplicate event.

        ``known`` says the event was fetched from the device rather than pushed (A56): it is the
        newest ``seq`` the gateway had seen of the session before. Such an event reaches only the
        sockets that are behind it, one the buffer already holds still does, and it cues a push
        only when it is newer than anything the gateway has been told of. ``skip`` names sockets
        that are sent none of it, which a catch-up does for one that could not take its burst.
        """
        seq = int_field(event, "seq")
        if seq is None:
            return False
        size = len(encode(frame).encode("utf-8"))
        if size > MAX_EVENT_BYTES:
            log.warning(
                "oversized event dropped",
                device_id=device.device_id,
                kind=text_field(event, "kind"),
                bytes=size,
            )
            return False
        stored = self._buffer_for(session_id).append(event, size)
        if not stored and known is None:
            return False
        if stored:
            if text_field(event, "kind") == "queue":
                # A6: `queue` describes current state rather than timeline history, so the
                # newest snapshot is kept for `session.subscribe`, not replayed from the buffer.
                self._remember_queue(session_id, event)
            # Recorded before the fan-out and without touching the disk, so no app can read a
            # summary that predates an event it has already been sent, and no event waits on SQLite.
            self.index.record_seq(session_id, seq)
            owner = await self.device_owner(device.device_id)
            self.activity.on_event(owner, device.device_id, session_id, event)
        # A5: apps address a session by (device_id, session_id) and a pushed event has to carry
        # the device identity the gateway derived from the token, not one the frame claimed.
        outgoing = {**frame, "device_id": device.device_id}
        async with self._lock:
            subscribers = [
                item
                for item in self._apps.values()
                if item.subscribed(session_id)
                and item not in skip
                and (known is None or item.behind(session_id, seq))
            ]
        for subscriber in subscribers:
            subscriber.subscribe(session_id, seq)
            await self._send_app(subscriber, outgoing)
        if stored and text_field(event, "kind") == "resume" and (known is None or seq > known):
            # A35: a pending resume changes no session state, so this event is the only thing
            # that can tell someone their session was paused, resumed or given up on.
            await self._notify_resume(device, session_id, event)
        return stored

    # ---- session index ----

    async def _store_session(self, device_id: str, summary: Frame) -> int | None:
        """Index a summary a device announced.

        Returns how far the gateway had seen the session before it (A56), or ``None`` when it had
        not seen it or the summary was refused.
        """
        stored = dict(summary)
        stored["device_id"] = device_id
        session_id = text_field(stored, "session_id")
        if not session_id or not await self._claim_session(device_id, session_id):
            return None
        closing = self._is_closing(session_id)
        previous = await self.index.get(session_id)
        indexed = await self.index.upsert(stored, closing=closing)
        if indexed is None:
            log.warning("session summary refused", device_id=device_id)
            return None
        # A56: a summary is the device's latest word on its queue. The event that emptied the queue
        # may have been lost with a link that was already dead, so the snapshot must not outlive it.
        if int_field(stored, "queued") == 0:
            self._queues.pop(session_id, None)
        owner = await self.device_owner(device_id)
        self.activity.on_summary(stored)
        await self.broadcast_user(owner, {"type": "session.updated", "session": indexed.summary})
        if indexed.unseen != (previous is not None and previous.unseen):
            self._badge_changed(owner, indexed)
        # A36, A56: an automatic update waits for the device to be quiet, which its summaries say.
        self._auto_update.on_session_change(device_id, indexed.summary)
        self._cue_transition(previous, indexed, owner, closing=closing)
        if self.board is not None:
            self.board.on_session_change(previous, indexed, owner)
        for listener in self.session_listeners:
            listener(indexed)
        return None if previous is None else previous.last_seq

    def _cue_transition(
        self, previous: IndexedSession | None, indexed: IndexedSession, owner: str, *, closing: bool
    ) -> None:
        """Cue a push when a session's state moved, unless nobody should be told."""
        # A session on its way out reports the end of its turn first (A39). The person who closed
        # it is not told that a turn finished.
        if closing:
            return
        # A session the gateway has never seen has no transition to report: an index that was
        # just created (or a device reconnecting after a wipe) must not produce a push storm.
        if self._on_session_transition is None or previous is None:
            return
        if previous.state != indexed.state:
            self._notify_transition(previous.state, indexed, owner)

    def _notify_transition(self, previous_state: str, indexed: IndexedSession, owner: str) -> None:
        """Run the push hook off the device read loop.

        A push is an outbound HTTP call to a browser vendor or to APNs. Awaiting it here would
        hold every later frame from the same device behind it, because that loop reads and
        dispatches one frame at a time. Whether an app is watching is decided now, at the
        transition, so the delivery running later cannot change the outcome.
        """
        hook = self._on_session_transition
        if hook is None:
            return
        transition = SessionTransition(
            previous_state=previous_state,
            state=indexed.state,
            session=indexed.summary,
            owner=owner,
            active_subscribers=self._active_subscribers(indexed.session_id, owner),
        )
        self._spawn_notification(self._run_transition(hook, transition))

    async def _run_transition(self, hook: TransitionHook, transition: SessionTransition) -> None:
        try:
            await hook(transition)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception(
                "session transition hook failed",
                session_id=text_field(transition.session, "session_id"),
            )

    async def _notify_resume(self, device: DeviceConnection, session_id: str, event: Frame) -> None:
        """Cue a push from a ``resume`` event (A35, §3.7).

        The device decided; the gateway only announces. Run off the read loop for the reason
        `_notify_transition` gives, and with the same rule about an app that is already watching.
        """
        hook = self._on_session_resume
        if hook is None:
            return
        owner = await self.device_owner(device.device_id)
        notice = SessionResumeNotice(
            status=text_field(event, "status"),
            session_id=session_id,
            device_id=device.device_id,
            owner=owner,
            active_subscribers=self._active_subscribers(session_id, owner),
        )
        self._spawn_notification(self._run_resume(hook, notice))

    async def _run_resume(self, hook: ResumeHook, notice: SessionResumeNotice) -> None:
        try:
            await hook(notice)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("session resume hook failed", session_id=notice.session_id)

    def _spawn_notification(self, work: Coroutine[Any, Any, None]) -> None:
        """Run work off the read loop as a task the shutdown drains.

        Push triggers and A38's ``terminal.detach`` both belong here: each would otherwise hold
        the next frame from the same device behind an outbound call.
        """
        task = asyncio.create_task(work)
        self._notifications.add(task)
        task.add_done_callback(self._notifications.discard)

    async def _forget_session(self, device_id: str, session_id: str) -> None:
        if not await self._claim_session(device_id, session_id):
            return
        removed = await self.index.remove(session_id)
        self._auto_update.on_session_removed(device_id, session_id)
        owner = await self.device_owner(device_id)
        await self._drop_session(device_id, session_id, owner)
        if removed is not None and removed.unseen:
            self._badge_changed(owner, removed)

    async def forget_device_sessions(self, device_id: str, owner: str) -> None:
        """Drop every session of a deleted device from the index and from the apps.

        The caller names the owner: the device's record is already gone by now, so a lookup here
        would find nobody to tell.
        """
        removed = await self.index.remove_for_device(device_id)
        for indexed in removed:
            await self._drop_session(device_id, indexed.session_id, owner)
        # An event that came after its session was removed is held in memory again, unindexed.
        for session_id in [held for held, by in self._owners.items() if by == device_id]:
            await self._drop_session(device_id, session_id, owner)
        marked = [indexed for indexed in removed if indexed.unseen]
        if marked:
            self._badge_changed(owner, marked[-1])
        self._terminals.release_device(device_id)
        self._device_owners.pop(device_id, None)

    async def _drop_session(self, device_id: str, session_id: str, owner: str) -> None:
        if self.board is not None:
            self.board.on_session_dropped(session_id)
        for listener in self.session_drop_listeners:
            listener(session_id)
        self._catchups.forget(session_id)
        self.activity.drop(session_id)
        self._buffers.pop(session_id, None)
        self._queues.pop(session_id, None)
        self._owners.pop(session_id, None)
        async with self._lock:
            for connection in self._apps.values():
                connection.unsubscribe(session_id)
        await self.broadcast_user(
            owner, {"type": "session.removed", "session_id": session_id, "device_id": device_id}
        )

    def _active_subscribers(self, session_id: str, owner: str) -> frozenset[str]:
        """The sign-ins of the owner's apps that are watching this session and were used lately.

        Heartbeat traffic deliberately does not count as activity: a phone with a backgrounded
        tab still answers ``ping``, and suppressing its notification would defeat the feature.
        The iPhone app is the one this cannot settle alone. It stays subscribed when it goes to
        the background or the phone locks, so being here says nothing about whether anyone is
        looking; the sign-ins are returned, not a verdict, so that push can tell that app from a
        browser or a desktop app.
        """
        return frozenset(
            connection.jti
            for connection in self._apps.values()
            if connection.username == owner
            and connection.subscribed(session_id)
            and connection.idle_for() <= ACTIVE_APP_WINDOW_SECONDS
        )

    # ---- the A47 mark ----

    def _is_closing(self, session_id: str) -> bool:
        """A close of this session was forwarded to its device (A39) and is still unanswered."""
        return any(item.closing == session_id for item in self._pending.values())

    async def _clear_closed_marks(self) -> None:
        """Take the kept mark off every closed session that still has one.

        No app was ever shown such a mark, so the count does not move and no phone is told.
        """
        cleared = await self.index.clear_closed_unseen()
        if cleared:
            log.info("marks taken off closed sessions", sessions=cleared)

    async def _handle_seen(self, connection: AppConnection, frame: Frame) -> None:
        """The person has this conversation in front of them, so its mark goes (A47, §6.2).

        The gateway's to answer, and idempotent: a session without the mark is answered `{}` and
        nobody else hears of it. Another account's session is `not_found`, as one that does not
        exist would be (A24).
        """
        identifier = request_id(frame)
        session_id = text_field(frame, "session_id")
        if not identifier or not session_id:
            if identifier:
                await self._send_app(
                    connection, error_reply(identifier, ERROR_BAD_REQUEST, "session_id is required")
                )
            return
        owner = await self._owner_of(session_id)
        if owner is None or not await self._reaches(connection, owner):
            await self._send_app(
                connection, error_reply(identifier, ERROR_NOT_FOUND, "unknown session")
            )
            return
        cleared = await self.index.clear_unseen(session_id)
        await self._send_app(connection, ok_reply(identifier, {}))
        if cleared is None:
            return
        await self.broadcast_user(
            connection.username, {"type": "session.updated", "session": cleared.summary}
        )
        self._badge_changed(connection.username, cleared)

    def _badge_changed(self, owner: str, indexed: IndexedSession) -> None:
        """One of the account's sessions gained or lost its mark, so the account's count moved."""
        if self._on_badge_change is None or not owner:
            return
        self._on_badge_change(
            BadgeChange(owner=owner, device_id=indexed.device_id, session_id=indexed.session_id)
        )

    async def _reply_with_mark(self, device_id: str, reply: Frame) -> Frame:
        """Mark the session a device's reply carries as the gateway has it (A47).

        A device never sends the mark, and an app may draw the reply's session in place of the
        copy it holds, so a marked row would otherwise lose its dot until the next update. The
        reply never adds a mark the index does not keep; it drops one the summary itself ends,
        as archiving or the session working again does, and shows it as the summary says: a
        session nothing holds shows none. So that row and list agree once the device publishes
        the same summary. A device never sends an `activity` either (A73): one it did send stops
        here, for whoever asked, and `_send_app` lays the gateway's over what an app is sent.
        """
        result = object_field(reply, "result")
        session = object_field(result, "session") if result is not None else None
        if result is None or session is None:
            return reply
        stored = await self.index.get(text_field(session, "session_id"))
        kept = (
            stored is not None
            and stored.device_id == device_id
            and stored.marked
            and next_unseen(stored.state, True, session)
        )
        shown = with_mark(dict(session), kept)
        shown.pop(ACTIVITY, None)
        return {**reply, "result": {**result, "session": shown}}

    # ---- helpers ----

    async def _announce_device(self, connection: DeviceConnection) -> None:
        record = await self.device_store.get(connection.device_id)
        if record is None:
            return
        self._remember_owner(record.device_id, record.username)
        await self.broadcast_user(
            record.username,
            {
                "type": "device.updated",
                "device": device_view(
                    record, online=True, latency_ms=connection.latency_ms, last_seen=_now_ms()
                ),
            },
        )

    async def _announce_stored_device(self, device_id: str) -> None:
        """Publish a device the gateway changed itself, with its connection state as it is now."""
        record = await self.device_store.get(device_id)
        if record is None:
            return
        self._remember_owner(record.device_id, record.username)
        await self.broadcast_user(
            record.username,
            {
                "type": "device.updated",
                "device": device_view(
                    record,
                    online=self.device_online(device_id),
                    latency_ms=self.latency_for(device_id),
                ),
            },
        )

    async def _send_app(self, connection: AppConnection, frame: Frame) -> None:
        try:
            # A73: laid over as the frame is queued, with nothing awaited in between, so no app is
            # sent an older line after a newer one.
            await connection.send(self.activity.laid_over(connection.username, frame))
        except SlowClientError:
            log.warning("app dropped: send queue exhausted", connection=connection.id)
            await self._drop_app(connection)
        except ConnectionError:
            await self._drop_app(connection)

    async def _drop_app(self, connection: AppConnection) -> None:
        async with self._lock:
            if self._apps.get(connection.id) is connection:
                del self._apps[connection.id]
        await connection.stop(code=CLOSE_SLOW_CLIENT, reason="slow client")

    async def _drop_device(self, connection: DeviceConnection) -> None:
        self._auto_update.forget(connection)
        async with self._lock:
            if self._devices.get(connection.device_id) is connection:
                del self._devices[connection.device_id]
                self._holds.end(connection.device_id)
        await connection.stop(code=CLOSE_SLOW_CLIENT, reason="slow client")

    async def _heartbeat_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(HEARTBEAT_TICK_SECONDS)
                await self.heartbeat_tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("heartbeat tick failed")

    async def heartbeat_tick(self) -> None:
        """Ping idle connections and close the ones that stopped answering."""
        now = time.monotonic()
        async with self._lock:
            connections = [*self._devices.values(), *self._apps.values()]
        for connection in connections:
            if connection.silent_for() > SILENT_TIMEOUT_SECONDS:
                log.info("closing silent connection", connection=connection.id)
                await connection.stop(code=1001, reason="no frames received")
                continue
            if now - connection.last_ping_at >= PING_INTERVAL_SECONDS:
                connection.note_ping_sent()
                try:
                    await connection.send({"type": "ping"})
                except (SlowClientError, ConnectionError):
                    await connection.stop(code=CLOSE_SLOW_CLIENT, reason="slow client")


def _subscribe_outcome(events: list[Frame], resync: bool, since_seq: int | None) -> str | None:
    """What a subscribe the buffer answered amounts to, or ``None`` when it was nothing to log."""
    if since_seq is None:
        return None
    if resync:
        return OUTCOME_RESYNC
    return OUTCOME_REPLAYED if events else None


def _no_room(identifier: str, kind: str) -> Frame:
    """The refusal of a frame there is no room for now, which another try can pass."""
    if kind == DEVICE_UPLOAD:
        return error_reply(identifier, ERROR_TIMEOUT, PIECES_BUSY_MESSAGE)
    return error_reply(identifier, ERROR_TOO_LARGE, FORWARD_BUSY_MESSAGE)


def _attachments_over_limit(frame: Frame) -> str | None:
    """Enforce the §5 attachment bounds, so a device never has to defend itself against them.

    A file that went up ahead of the message (A78) is only named in it and has no size here.
    """
    attachments = frame.get("attachments")
    if not isinstance(attachments, list):
        return None
    if len(attachments) > MAX_FILES:
        return f"at most {MAX_FILES} files per message"
    carried = [
        item["data_base64"]
        for item in attachments
        if isinstance(item, dict) and isinstance(item.get("data_base64"), str)
    ]
    if len(carried) > MAX_ATTACHMENTS:
        return f"at most {MAX_ATTACHMENTS} attachments per message"
    # 4 base64 characters carry 3 bytes; compare without decoding megabytes to count them.
    if any(len(encoded) // 4 * 3 > MAX_ATTACHMENT_BYTES for encoded in carried):
        return f"attachments are limited to {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MiB each"
    return None


def _piece_over_limit(frame: Frame) -> str | None:
    """Hold a piece of a file to the size every bound on pieces counts on (A78)."""
    if frame_type(frame) != DEVICE_UPLOAD:
        return None
    if len(text_field(frame, "data")) > UPLOAD_PIECE_CHARS:
        return f"a piece is limited to {UPLOAD_PIECE_BYTES // 1024} KiB"
    return None


def _log_history(device_id: str, pending: _Pending, frame: Frame, size: int) -> None:
    """One line per `session.history` an app asked a device for: how long, how big, never what.

    `chars` is the length of the reply's text as the device sent it. An app opening a
    long session waits on this request, and A60's brief pages are there to shorten it.
    """
    result = frame.get("result")
    events = result.get("events") if isinstance(result, dict) else None
    log.info(
        "history forwarded",
        device_id=device_id,
        session_id=pending.session_id,
        brief=pending.brief,
        ok=frame.get("ok") is True,
        events=len(events) if isinstance(events, list) else None,
        chars=size,
        ms=int((time.monotonic() - pending.started) * 1000),
    )


def _session_being_closed(frame: Frame) -> str:
    """The session a forwarded frame closes (A39), or nothing when it closes none."""
    if frame_type(frame) == SESSION_ARCHIVE and frame.get("archived"):
        return text_field(frame, "session_id")
    return ""


def _payload_bytes(frame: Frame) -> int:
    """How much of a file, or of several, one forwarded frame carries, without copying any of it.

    Only the base64 strings can be large, and their lengths are known in O(1), so the in-flight
    budget is measured without materialising the encoded frame a second time.
    """
    if frame_type(frame) == DEVICE_UPLOAD:
        return len(text_field(frame, "data"))
    attachments = frame.get("attachments")
    if not isinstance(attachments, list):
        return 0
    total = 0
    for item in attachments:
        if isinstance(item, dict):
            encoded = item.get("data_base64")
            if isinstance(encoded, str):
                total += len(encoded)
    return total


def _agent_list(value: Any) -> list[dict[str, Any]]:
    """The agents a device announced, bounded exactly as ``POST /api/devices/enroll`` bounds them.

    The blob is stored, re-broadcast inside `device.updated` to every app socket of the account
    and returned by `GET /api/devices`, so an unbounded list on this path would reach an app queue
    that drops the socket at 16 MiB. A gateway limit, not a wire rule: the protocol says nothing
    about how many agents a machine may have.
    """
    if not isinstance(value, list):
        return []
    kept = []
    for item in value[:MAX_ANNOUNCED_AGENTS]:
        if isinstance(item, dict) and len(encode(item)) <= MAX_AGENT_ENTRY_BYTES:
            kept.append(item)
    return kept


def _now_ms() -> int:
    return int(time.time() * 1000)
