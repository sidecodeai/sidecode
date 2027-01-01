"""What a client that stops leaves for the next one, and how that one goes on with it (A86).

An update restarts the client, and a computer whose sessions overlap for days has no moment at which
none of them works. Some of that work goes on without the client, because the agent runs in a
process of its own: Claude Code in a terminal the client is attached to, and Codex on the shared
app-server (`agents.base.Outlives`). As the client stops, what it knows of such a session is written
down, and nothing is said of it: the apps go on showing its turn, its cards and its queue. The next
client puts all of that back before it says anything, so its first `hello` says what the last one
left, and goes on from there.

The other side of an attached session dials the new client in its own time: the CLI's bridge, the
proxy of its terminal, the hook behind a question. Until then the session stands as it was left, and
a request that needs one of them waits for it (`back`). What does not come in `DIAL_WAIT` has gone,
and is let go of as it is when it goes while a client runs. A session of an agent's own service
waits for that service instead.

Messages in Up next are taken along for every session, whoever runs its agent. Where the agent ended
with the last client and the next one was about to go out, they go on by themselves once it can
start again. Otherwise they wait for the person: the stop cut a turn off, now or a client ago, and
only the person knows what that left undone.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
from collections.abc import Coroutine
from typing import TYPE_CHECKING, Any

from ..agents.base import Outlives, outlives
from ..agents.claude import tail_state
from ..agents.claude.transcripts import TranscriptTailer
from ..errors import Stopping, TerminalNotReady
from ..logging_setup import logger
from ..models import Session, now_ms
from . import carried_shared
from .busy import BUSY_STATES
from .carried import Carried, Clock, Record, sign_off, take, write
from .carried_items import pack_all, unpack_all

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .attach import Attachment
    from .hub import SessionEntry, SessionHub
    from .shared import SharedState

log = logger("rc_client.carry_over")

# How long what was attached to the last client has to dial this one: a bridge that lost its daemon
# looks for one every five seconds at the latest (`channel/link.py`).
DIAL_WAIT = 20.0
# How long an agent's own service has to take a session up. Reaching a shared daemon and its threads
# takes its time on a loaded machine.
SERVICE_WAIT = 180.0
# How often something is looked at that is waited for.
POLL = 0.05
SERVICE_POLL = 0.5
# How far back in the stored history the open cards of a turn are looked for.
CARDS_BACK = 1000
BRIDGE_PENDING = "the terminal for this session has not reconnected yet; try again in a moment"
NOT_TAKEN_UP = "this session has not been taken up again yet; try again in a moment"

# What an app shows of a session, which stays as it is over the restart.
_AS_SHOWN = ("state", "state_detail", "turn", "control", "subagents")
# What the registry adds to an event, which is no part of what the event says.
_ROW_KEYS = frozenset({"seq", "first_seq", "ts", "kind", "status"})


class CarryOver:
    """The two ends of a restart: `write_down` in the client that stops, `take_up` in the next."""

    def __init__(self, hub: SessionHub) -> None:
        self.hub = hub
        # Where the readers of attached sessions' transcripts stand: left by the mirror that stops,
        # and picked up by the one that starts.
        self.readers: dict[str, TranscriptTailer] = {}
        self.dial_wait = DIAL_WAIT
        self.service_wait = SERVICE_WAIT
        # The CLIs the client can type into, by pid: as it stops, those the next one may expect; as
        # it starts, those whose terminal has still to dial.
        self._terminals: set[int] = set()
        # The sessions in the record this client has written, and those of them that go on.
        self._written: set[str] = set()
        self._going_on: set[str] = set()
        self._watches: set[asyncio.Task[None]] = set()
        # When this client went on with what the last one left, on the monotonic clock.
        self.taken_up_at = -math.inf

    # ------------------------------------------------------------- the stop

    def begin(self) -> None:
        """The client is stopping: note which CLIs it can type into, while it still can."""
        self._terminals.update(self.hub.ptys.pids())

    def write_down(self) -> None:
        """Store what the next client needs of the sessions that go on, and every waiting message.

        A session that cannot be written down ends with this client, as if there were no next one.
        What is written later takes the place of what was written before.
        """
        self.begin()
        clock = Clock()
        sessions: dict[str, str] = {}
        going_on: set[str] = set()
        for session_id, entry in list(self.hub.entries.items()):
            try:
                packed = self._pack(entry, clock)
                if packed is None:
                    continue
                sessions[session_id] = json.dumps(packed)
            except Exception:
                log.exception("a session could not be written down")
                continue
            if "control" in packed:
                going_on.add(session_id)
        if not sessions and not self._written:
            return
        write(self.hub.registry, sessions, clock)
        self._written, self._going_on = set(sessions), going_on
        log.info("wrote down what the next client takes up", going_on=len(going_on))

    def sign_off(self) -> None:
        """Nothing more is said of a session: the next client can tell whether another one has."""
        if self._written:
            sign_off(self.hub.registry, self._written)

    def keeps(self, entry: SessionEntry) -> bool:
        """Whether the record has this session's waiting messages, whose files stay then."""
        return entry.session.session_id in self._written

    def goes_on(self, entry: SessionEntry) -> bool:
        """Whether the record has this session as one that goes on without the client."""
        return entry.session.session_id in self._going_on

    def _pack(self, entry: SessionEntry, clock: Clock) -> dict[str, Any] | None:
        session, state, carried = entry.session, entry.shared, entry.carried
        runner: object = entry.runner
        served = carried is not None or (_at_work(session) and outlives(runner))
        packed: dict[str, Any] = {"queue": pack_all(entry.queue, clock)}
        if state is None and not served:
            packed["due"] = entry.drain_due and not _at_work(session)
            return packed if entry.queue else None
        packed |= {name: getattr(session, name) for name in _AS_SHOWN}
        packed["begun"] = entry.channel.begun
        packed["transcript"] = entry.transcript
        if state is not None:
            reader = self.readers.get(session.session_id)
            read = reader.limit if reader is not None else None
            packed["shared"] = carried_shared.pack(state, session.turn, read, clock)
            packed["sent"] = pack_all(entry.sent.values(), clock)
            packed["reader"] = tail_state.pack(reader) if reader is not None else None
            packed["typeable"] = state.attachment.pid in self._terminals
        elif carried is not None:
            # This client stops before the service has taken it up from the last one.
            packed["runner"], packed["away"] = carried.runner, carried.away
        elif isinstance(runner, Outlives):
            packed["runner"] = runner.carried()
        return packed

    async def close(self) -> None:
        """Wait for nothing any more."""
        watches = list(self._watches)
        for task in watches:
            task.cancel()
        for task in watches:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    # ------------------------------------------------------------ the start

    async def take_up(self) -> None:
        """Put back what the last client wrote down, before anything is said of a session.

        What cannot be read stays as `SessionHub.load` left it, as after a client that was killed.
        """
        clock = Clock()
        record = take(self.hub.registry, clock)
        if record is None:
            return
        self.taken_up_at = clock.mono
        for session_id, packed in record.sessions.items():
            entry = self.hub.entries.get(session_id)
            if entry is None:
                continue
            for part in (self._take_messages, self._take_session):
                try:
                    await part(entry, packed, record, clock)
                except Exception:
                    log.exception("a session the last client left could not be taken up")
        log.info(
            "took up what the last client left",
            sessions=len(record.sessions),
            away=round(record.away, 1),
        )

    async def _take_messages(
        self, entry: SessionEntry, packed: dict[str, Any], record: Record, clock: Clock
    ) -> None:
        """Up next is as it was, however long ago: its messages are the person's.

        They go on by themselves only where the next one was about to go out as the client stopped.
        """
        queue = unpack_all(packed.get("queue"), clock)
        if not queue:
            return
        session_id = entry.session.session_id
        entry.queue, entry.session.queued = queue, len(queue)
        self.hub.queue_is_back(session_id)
        entry.drain_due = packed.get("due") is True and record.fresh

    async def _take_session(
        self, entry: SessionEntry, packed: dict[str, Any], record: Record, clock: Clock
    ) -> None:
        """A session whose agent went on is what it was. After too long nothing is known of it."""
        state = None
        if "shared" in packed:
            state = self._attached(entry, packed, clock)
        elif "runner" in packed:
            away = record.away + float(packed.get("away") or 0.0)
            entry.carried = Carried(dict(packed["runner"]), away)
        else:
            return
        for name in _AS_SHOWN:
            setattr(entry.session, name, packed.get(name))
        entry.channel.begun = dict(packed.get("begun") or {})
        entry.transcript = packed.get("transcript") or entry.transcript
        if state is None:
            if record.fresh:
                self._watch(self._await_service(entry), "carried-service")
            else:
                await self.hub.let_carried_go(entry)
            return
        entry.shared = state
        entry.holder_pid = state.attachment.pid or None
        if not record.fresh:
            self.readers.pop(entry.session.session_id, None)
            control = self.hub.released_control(entry)
            await self.hub.shared.closed(entry, state.attachment, control)
            return
        self._watch(self._await_bridge(entry, state), "carried-bridge")
        self._watch(self._await_hooks(entry), "carried-hooks")

    def _attached(self, entry: SessionEntry, packed: dict[str, Any], clock: Clock) -> SharedState:
        """The state of an attached session, with its transcript's reader and its injections."""
        reader = tail_state.unpack(packed["reader"]) if packed.get("reader") else None
        read = reader.limit if reader is not None else None
        state = carried_shared.unpack(packed["shared"], packed.get("turn"), read, clock)
        sent = unpack_all(packed.get("sent"), clock)
        entry.sent = {str(item["message_id"]): item for item in sent}
        if reader is not None:
            self.readers[entry.session.session_id] = reader
        if packed.get("typeable"):
            self._terminals.add(state.attachment.pid)
        return state

    def agent_started(self, agent: str) -> None:
        """An agent can be driven again: messages that were next to go out go out."""
        for entry in list(self.hub.entries.values()):
            if entry.drain_due and entry.session.agent == agent:
                self.hub.schedule_drain(entry)

    # ------------------------------------------------------------- waiting

    async def back(self, entry: SessionEntry, until: float, card: str = "") -> None:
        """Wait until the other side of a session has dialled this client, or `until`, and refuse.

        That is the bridge, and the terminal where there was one, for an attached session, and its
        runner for one of an agent's own service. The answer to a `card`, which is its request id,
        waits for the hook that takes it as well. Any other session has nothing to wait for.
        """
        loop = asyncio.get_running_loop()
        while (missing := self._missing(entry, card)) is not None:
            if self.hub.closing:
                raise Stopping
            left = until - loop.time()
            if left <= 0:
                raise TerminalNotReady(missing)
            await asyncio.sleep(min(POLL, left))

    def _missing(self, entry: SessionEntry, card: str) -> str | None:
        """What a request to this session would be refused with now; None when nothing is."""
        if entry.carried is not None and entry.runner is None:
            return NOT_TAKEN_UP
        state = entry.shared
        if state is None:
            return None
        pid = state.attachment.pid
        if self.hub.ptys.get(pid) is not None:
            self._terminals.discard(pid)
        hook = self.hub.shared.hook_behind(state, card) if card else None
        if state.away or pid in self._terminals or (hook is not None and hook.away):
            return BRIDGE_PENDING
        return None

    def _watch(self, waiting: Coroutine[Any, Any, None], name: str) -> None:
        task = asyncio.get_running_loop().create_task(waiting, name=name)
        self._watches.add(task)
        task.add_done_callback(self._watches.discard)

    async def _await_bridge(self, entry: SessionEntry, state: SharedState) -> None:
        """Hand an attached session back unless its CLI's bridge dials this client in time.

        A CLI that ended meanwhile is not waited for. What it wrote last is read first, because that
        says how its turn ended.
        """
        attachment = state.attachment
        another = await self._another_process(attachment)
        if another:
            entry.holder_pid = None
        ended = another or await self.hub.cli_ended(attachment.pid, self.dial_wait)
        if ended and state.away and entry.shared is state:
            await self.hub.shared.ended_unheard(entry)
        self._terminals.discard(attachment.pid)
        if state.away and entry.shared is state and not self.hub.closing:
            log.info("the CLI of a session the last client left did not dial this one")
            await self.hub.attach_closed(attachment)

    async def _another_process(self, attachment: Attachment) -> bool:
        """Whether a later process was given the pid of the CLI the last client was attached to."""
        if attachment.pid <= 0 or attachment.started is None:
            return False
        try:
            started = await self.hub.process_start(attachment.pid)
        except OSError as exc:
            # A machine that is short of processes cannot look: it is taken for the same one.
            log.warning("the CLI's process could not be looked at", error=type(exc).__name__)
            return False
        return started is not None and started != attachment.started

    async def _await_hooks(self, entry: SessionEntry) -> None:
        """Let go of the hooks that have not come back when the bridge should have.

        Nobody can answer their questions any more, and a plan waits for what its transcript says.
        """
        await asyncio.sleep(self.dial_wait)
        if not self.hub.closing:
            async with entry.lock:
                await self.hub.shared.hooks_lost(entry)

    async def _await_service(self, entry: SessionEntry) -> None:
        """Let a session go that its agent's service has not taken up in time.

        One it has taken up is handed what waits for it, unless a turn is under way there.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.service_wait
        while entry.carried is not None and loop.time() < deadline:
            await asyncio.sleep(SERVICE_POLL)
        session_id = entry.session.session_id
        if self.hub.closing or self.hub.entries.get(session_id) is not entry:
            return
        if entry.carried is not None:
            log.info("no service took up a session the last client left", agent=entry.session.agent)
            await self.hub.let_carried_go(entry)
        else:
            self.hub.schedule_drain(entry)

    async def end(self, entry: SessionEntry) -> None:
        """End the turn of a session its agent does not have any more, and the cards in it."""
        if entry.carried is None:
            return
        entry.carried = None
        channel, turn = entry.channel, entry.session.turn
        for card in self._open_cards(entry.session.session_id):
            fields = {key: value for key, value in card.items() if key not in _ROW_KEYS}
            await channel.emit(str(card["kind"]), **fields, status="expired")
        if turn is None:
            await channel.set_state("idle")
            return
        took = max(0, now_ms() - int(turn.get("started_at") or now_ms()))
        await channel.end_turn("stopped", took)

    def _open_cards(self, session_id: str) -> list[dict[str, Any]]:
        """The cards that wait for an answer, as the stored history has them."""
        events, _ = self.hub.registry.history(session_id, limit=CARDS_BACK)
        return [
            event
            for event in events
            if event.get("kind") in {"approval", "question"} and event.get("status") == "pending"
        ]


def _at_work(session: Session) -> bool:
    return session.turn is not None or session.state in BUSY_STATES
