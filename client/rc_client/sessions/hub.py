"""The session hub: create, drive, queue, mirror and tear down sessions."""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Protocol

from .. import attachments, exits, procscan
from ..agents.base import AttachmentSteering, SessionRunner, agent_idle
from ..agents.claude import live, transcripts
from ..agents.claude.background import QuietBridges
from ..agents.claude.holders import Holder, HolderScan, hang_up, wake
from ..agents.codex.daemon.service import CodexDaemonService
from ..agents.codex.daemon.session import CodexDaemonSession
from ..agents.codex.models import catalog_cache
from ..agents.command_report import report
from ..agents.grok.adapter import GrokRunner
from ..agents.grok.service import GrokLeaderService
from ..agents.holding import Holding
from ..agents.pi.adapter import PiRunner
from ..agents.pi.service import PiExtensionService
from ..agents.registry import (
    CommandsSpec,
    RunnerSpec,
    offline_commands,
    offline_skills,
    runner_for,
    terminal_conflict,
    terminal_holding,
)
from ..attachments import check as check_files
from ..attachments import upload_ids
from ..config import DEFAULT_CLAUDE_SETTING_SOURCES
from ..errors import RcError, Stopping, TerminalNotReady, Updating
from ..events import brief_event
from ..git import create_worktree, remove_worktree, session_git, slugify
from ..logging_setup import logger
from ..models import (
    UNSET,
    AgentInfo,
    Choice,
    Command,
    Control,
    Session,
    SpeedSetting,
    title_from_message,
    title_from_text,
)
from ..registry import Registry
from . import command_lines, offsets, own_commands, rename, titles
from .attach import Attachment, HookQuestion, SessionStart, TurnHook
from .bindings import Binding, TerminalBindings
from .carried import Carried
from .carry_over import BRIDGE_PENDING, CarryOver
from .channel import SessionChannel
from .command_lines import CommandLine
from .ending import close_terminal, has_left, holds_terminal, let_go
from .idle import IdleRelease, unused
from .limits import TurnEnd
from .ptys import PtyLinks
from .queue import ahead, forget, hold, queue_ts_from, snapshot_entry
from .resume import ResumeScheduler
from .shared import EXIT_SETTLE, SharedControl, SharedState

log = logger("rc_client.hub")

Publisher = Callable[[dict[str, Any]], Awaitable[None]]
MAX_TEXT_BYTES = 64 * 1024
# How many removals may wait for a link: a link that never comes back would
# otherwise grow them without end. A59 can withdraw thousands of `codex exec`
# runs at once, and every removal past the bound stays in the apps for good.
MAX_PENDING_REMOVALS = 10_000
# What a removal's link is while the link could not take its frame: said again on the next pass.
UNSAID = -1
# The room in the link's queue that repeated removals leave to everything else.
REMOVAL_HEADROOM = 512
# How long closing a session may take before the reply goes out anyway (A39).
# An agent that will not die is still let go of here: the person asked for the
# session to be closed, and a request that never answers helps nobody.
CLOSE_TIMEOUT = 8.0
# How long a send waits for the bridge of a live terminal CLI that holds its session, and how often
# it looks. A bridge that lost the daemon dials back within its own backoff, five seconds at most
# (`channel/link.py`).
BRIDGE_WAIT = 5.0
BRIDGE_POLL = 0.05
SCAN_FAILED = "could not tell whether a terminal holds this session; try again in a moment"
# How long an app's request waits for a look at who holds its session, which has the session's lock.
LOOK_LIMIT = 3.0
# How long the device watches a CLI whose bridge has gone for the CLI to end as well: a CLI
# that quits writes its last rows and runs its own hooks after its bridge has closed.
EXIT_WATCH = 10.0
# How long a terminal proxy has to be found without its window before the device ends it (A72). One
# that goes by itself first gives a CLI that stays up to 16 s, and the signals only it would send.
ABANDONED_FOR = 30.0
# How long what is under way in a session has to come to its end as the daemon stops (A86).
LAST_ACTS_WAIT = 2.0


async def _never_waits(entry: SessionEntry) -> bool:
    """Without a daemon there is no update to wait for."""
    return False


async def _promptly[T](look: Awaitable[T]) -> T | None:
    """What a look at the processes found, or None when it took longer than `LOOK_LIMIT`.

    What hangs in it, a read of a process stuck in the kernel say, is left to its own thread.
    """
    try:
        async with asyncio.timeout(LOOK_LIMIT):
            return await look
    except TimeoutError:
        return None


def _untold() -> TerminalNotReady:
    log.warning("the process table could not be read to tell who holds a session")
    return TerminalNotReady(SCAN_FAILED)


def _note_terminal(entry: SessionEntry, found: Holding) -> None:
    entry.transcript = entry.transcript or found.path
    entry.holder_pid = found.proc.pid if found.proc is not None else None
    entry.holder_identity = found.proc.identity if found.proc is not None else None


def _as_int(value: Any, field: str) -> int | None:
    """Coerce an app-supplied number, reporting a protocol error when it is not one."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise RcError("bad_request", f"{field} must be an integer") from exc


class Steerable(Protocol):
    """What a running turn is steered through: a runner, or an attachment (A14, A51)."""

    @property
    def supports_steer(self) -> bool: ...

    async def steer(self, text: str, block_id: str | None = None) -> bool: ...


@dataclass(slots=True)
class SessionEntry:
    session: Session
    channel: SessionChannel
    runner: SessionRunner | None = None
    queue: list[dict[str, Any]] = field(default_factory=list)
    holder_pid: int | None = None
    holder_identity: tuple[int, str] | None = None
    transcript: str | None = None
    shared: SharedState | None = None
    # What the last client left of a turn that went on without it, until the agent's own service
    # has taken it up (A86).
    carried: Carried | None = None
    # The messages an attachment injected, by their channel id, until the
    # transcript says what became of them; a bridge registering again keeps
    # them (A51).
    sent: dict[str, dict[str, Any]] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # Lets one `session.send` or `session.command` at a time through to the session, in the order
    # they arrived. It is taken before the lock, and held across the wait for a bridge that the
    # lock must stay free for.
    gate: asyncio.Lock = field(default_factory=asyncio.Lock)
    # The one task handing the queue its next message, and whether that is still to be done: it is
    # asked again while it runs, and waits for an update or for the next client (A43, A86).
    drainer: asyncio.Task[None] | None = None
    drain_due: bool = False
    # When the session was last used on the monotonic clock: a request, a
    # process started, a turn ended. What the idle release counts from (A58).
    active_at: float = field(default_factory=time.monotonic)
    # Set while Close ends the CLI a terminal runs the session in (A61): what the
    # CLI's going says of the session waits for the close's own one publish.
    ending: bool = False
    # When such a close last filed the session, on the hub's monotonic clock: a
    # bridge that came before that may be the one of the CLI it has ended.
    closed_at: float = 0.0
    # What `updated_at` was when a terminal last let go of the session, which moves it too.
    let_go_at: int = 0
    # What lets go of the runner of a close, which can take longer than the close (A39).
    leaving: asyncio.Task[None] | None = None
    # Held by a close. Another one waits for it, and finds nothing left to end.
    closes: asyncio.Lock = field(default_factory=asyncio.Lock)


class SessionHub:
    def __init__(
        self,
        registry: Registry,
        publish: Publisher,
        device_id: str,
        agents: Callable[[], list[AgentInfo]],
    ) -> None:
        self.registry = registry
        self.publish = publish
        self.device_id = device_id
        self._agents = agents
        self.entries: dict[str, SessionEntry] = {}
        self.shared = SharedControl(self)
        # A86: what goes over to the next client when this one stops, and came from the last.
        self.carry_over = CarryOver(self)
        # The pseudo-terminals the shim started, by CLI pid (A40). The daemon
        # hands over the attach server's own registry; on its own the hub has
        # an empty one, so nothing here depends on the socket being up.
        self.ptys = PtyLinks()
        # Amendment A35: what the device does about a session the usage limit
        # stopped. Replaceable so a test can drive it from its own clock.
        self.resumes = ResumeScheduler(self)
        # A58: the processes of held sessions nobody has used for a while are stopped.
        self.idle = IdleRelease(self)
        # Set by the daemon once the shared Codex app-server answers a handshake
        # (amendment A11); absent means the per-session spawn path.
        self.codex_daemon: CodexDaemonService | None = None
        # Set by the daemon when the pi extension socket is listening (A26).
        self.pi_extensions: PiExtensionService | None = None
        # Set by the daemon so Grok sessions can run on the machine's shared
        # leader when the person's configuration asks for it (A28).
        self.grok_leader: GrokLeaderService | None = None
        # `[claude] setting_sources`, which a Claude session of the device's reads; from the daemon.
        self.claude_sources: Sequence[str] = DEFAULT_CLAUDE_SETTING_SOURCES
        # The session each terminal CLI's hook last put it in, by its own pid. It outlives the
        # daemon, so a restart does not send an attachment back to the session its CLI started in.
        self.bindings = TerminalBindings(registry)
        # When a CLI started, which tells it from a later process given its pid. Replaceable so
        # a test can name a process that is not there.
        self.process_start = procscan.process_start
        # Whether a CLI ends within a time, as the kernel reports it; replaceable likewise.
        self.process_ended: Callable[[int, float], Awaitable[bool]] = exits.ended
        # Removals the device made on its own initiative, and the link each
        # went out on. A frame published while the link is down is dropped, so
        # each one is said again on the next link.
        self._removed: list[tuple[int, str]] = []
        self._link = 0
        # Whether the gateway link is up right now; the daemon wires the real
        # answer in, so a repeated removal is never published into a gap.
        self.link_up: Callable[[], bool] = lambda: True
        # How many more frames the link takes right now; past that it drops them.
        self.link_room: Callable[[], int] = lambda: MAX_PENDING_REMOVALS
        # Queue a frame on the link and say when it is written (`GatewayLink.offer`); without it
        # a frame published is taken as said.
        self.offer: Callable[[dict[str, Any]], asyncio.Future[bool] | None] | None = None
        # The repeated removals the link has queued and not yet written, by session.
        self._unwritten: dict[str, asyncio.Future[bool]] = {}
        # Whether something may act through an agent yet: after a restart each agent starts in
        # the background, and the daemon wires in which have (`Daemon._may_act`).
        self.may_act: Callable[[str], bool] = lambda agent: True
        # Whether what the device would send to a session by itself waits for an update of the
        # client, which drains its queue again when it is over (`DeviceUpdate.holds`, A86).
        self.waits_for_update: Callable[[SessionEntry], Awaitable[bool]] = _never_waits
        # The sessions an app has asked something of since the daemon started (A58).
        self._app_touched: set[str] = set()
        # The requests being served, by session and request id, and what they will answer.
        self._flying: dict[tuple[str, str], asyncio.Future[dict[str, Any]]] = {}
        # Set when the daemon stops: no queue is drained after that.
        self._closed = False
        # The sessions that had messages in their Up next when the daemon last stopped, until the
        # gateway has been told that the queue is empty (`clear_stale_queues`).
        self._stale_queues: list[str] = []
        # The sessions whose queue changed while the link was down, until the gateway has been
        # told what it holds now (`republish_queues`).
        self._unsaid_queues: set[str] = set()
        # The CLIs whose bridge closed while they lived on, watched for their end, by pid.
        self._exit_watches: dict[int, asyncio.Task[None]] = {}
        # The bridges of background sessions nobody has said anything in yet (A72).
        self.quiet = QuietBridges(self)
        # The proxies the last scan found abandoned, by pid and start time, and when one first did
        # (A72). The clock is replaceable, so a test need not wait.
        self._abandoned: dict[tuple[int, str], float] = {}
        self.monotonic: Callable[[], float] = time.monotonic
        # The CLIs the last scan found without their proxy that have been continued (A72).
        self._woken: set[tuple[int, str]] = set()

    # ------------------------------------------------------------- accessors

    def agent_info(self, agent: str) -> AgentInfo:
        for info in self._agents():
            if info.agent == agent:
                return info
        raise RcError("agent_unavailable", f"unknown agent {agent}")

    def snapshot(self) -> list[dict[str, Any]]:
        """The sessions a `hello` announces, and the mark that a link is starting."""
        self._link += 1
        return [entry.session.to_dict() for entry in self.entries.values()]

    def entry(self, session_id: str) -> SessionEntry:
        entry = self.entries.get(session_id)
        if entry is None:
            raise RcError("not_found", f"unknown session {session_id}")
        return entry

    def _channel(self, session: Session) -> SessionChannel:
        """A channel wired to the hub, so every turn's end reaches the scheduler."""
        channel = SessionChannel(self.registry, session, self.publish)
        channel.on_turn_end = self._turn_ended
        channel.on_queue_change = self._queue_changed
        return channel

    def _queue_changed(self, session: Session) -> None:
        """A queue changed. With the link down the frame that says so is dropped, and the gateway
        goes on serving the snapshot it had, so the session is said again once there is a link."""
        if not self.link_up():
            self._unsaid_queues.add(session.session_id)

    async def _turn_ended(self, session: Session, end: TurnEnd) -> None:
        """Amendment A35: a turn the usage limit ended schedules its own resume."""
        entry = self.entries.get(session.session_id)
        if entry is not None:
            entry.active_at = time.monotonic()
        await self.resumes.on_turn_end(session, end)

    # ----------------------------------------------------------------- held

    @staticmethod
    def holds(entry: SessionEntry) -> bool:
        """Whether the session is the device's until the person closes it (A58).

        One the device launched, and one an app's message took, are held: the
        flag is stored with the session from the moment it is set. A session
        launched before A58 never had it, so it is not held, and keeps going
        to the Archive when nothing holds it, as it always did. Close lets go.
        A terminal may still take a held session for a while, and when it
        leaves, the session is the device's again rather than nobody's.
        """
        session = entry.session
        return session.held and not session.archived

    def released_control(self, entry: SessionEntry) -> Control:
        """What a session is once no terminal holds it: the device's when it holds it (A58)."""
        return "remote" if self.holds(entry) else "none"

    async def _publish_control(self, entry: SessionEntry, control: Control) -> None:
        """Change `control` the way every change of it travels: a `meta` event, then the summary."""
        if entry.session.control == control:
            return
        entry.session.control = control
        await entry.channel.emit("meta", control=control)
        await entry.channel.publish_summary()

    async def _hold(self, entry: SessionEntry) -> None:
        """An app's message reached a session nothing holds: it is the device's from now on (A58).

        This is one the device drives through somebody else's process, a Codex thread on the shared
        daemon or a Grok session on the leader; one it does not drive is taken as it is resumed.
        """
        entry.session.held = True
        await self._settle_control(entry)

    async def _settle_control(self, entry: SessionEntry) -> None:
        """Say who holds a session the device now drives.

        A Codex thread on the shared daemon and a Grok session on the leader
        have their own tables (A11, A28), which say `remote` for a session the
        device holds (A58); a process of the device's own is `remote` outright.
        """
        runner = entry.runner
        if self.codex_daemon is not None and isinstance(runner, CodexDaemonSession):
            await self.codex_daemon.publish_control(entry)
        elif self.grok_leader is not None and isinstance(runner, GrokRunner) and runner.attached:
            await self.grok_leader.publish_control(entry)
        else:
            await self._publish_control(entry, "remote")

    def own_process(self, entry: SessionEntry) -> bool:
        """Whether the session runs in a process this device started and may stop.

        A runner says so with `private_process`: Claude's and pi's always, Antigravity's while
        `agy` has nothing of its own still to come (A64). The session of a Take over counts too,
        though the device does not hold it (A58): a terminal that comes back to it is to have it
        alone as well.
        """
        return bool(getattr(entry.runner, "private_process", False))

    async def release_process(self, entry: SessionEntry, *, keep_queue: bool = False) -> bool:
        """Stop the device's own process of a session nothing is going on in; the row stays (A58).

        The session keeps `remote` and `idle`, and the next message starts the
        process again. False when something is going on after all: a request
        on its way through, a turn, a queued message. With `keep_queue` the
        queued messages stay behind instead: a terminal that may have the
        session open takes it even while they wait, and they go out once the
        device has it again (A64).
        """
        runner = entry.runner
        if runner is None or not unused(entry, queued=keep_queue) or entry.lock.locked():
            return False
        async with entry.lock:
            if entry.runner is not runner or not unused(entry, queued=keep_queue):
                return False
            entry.runner = None
            with contextlib.suppress(Exception):
                await runner.close()
            self._mark_released(entry)
        return True

    async def _make_way(self, session_id: str) -> None:
        """A terminal is taking a session the device runs: its own idle process goes first (A58).

        Two processes writing one transcript would interleave two
        conversations; the device's gives way when nothing is going on in it,
        and is otherwise left to refuse the terminal as before.
        """
        entry = self.entries.get(session_id)
        if entry is not None and self.own_process(entry) and await self.release_process(entry):
            log.info("let a terminal take a session the device held, stopping its own process")

    def load(self) -> None:
        """Restore persisted sessions as terminal-free records with no process running.

        A session the device holds — one it launched, or one an app's message
        took — comes back `remote`, as it was until the person closed it, and
        the next message starts its process (A58); every other one comes back
        `none`, resumable. `resume` is not restored here: a pending one belongs
        to the scheduler, which reads its own records back and puts them on the
        sessions (A35). What the last client left of a session that went on
        without it comes after this (`take_up`, A86).
        """
        self.bindings.load()
        for session in self.registry.load_sessions():
            if not session.session_id or not session.agent:
                continue
            session.device_id = self.device_id
            session.state = "stopped" if session.archived else "idle"
            session.turn = None
            if session.queued:
                self._stale_queues.append(session.session_id)
            session.queued = 0
            session.resume = None
            entry = SessionEntry(session=session, channel=self._channel(session))
            session.control = self.released_control(entry)
            self.entries[session.session_id] = entry

    async def take_up(self) -> None:
        """Go on with what the last client left, after `load` and before anything is said (A86)."""
        await self.carry_over.take_up()

    def write_down(self) -> None:
        """Leave the next client what it needs of the sessions that go on without this one (A86).

        After everything that changes a session has stopped, and before anything is let go of.
        """
        self.carry_over.write_down()

    def sign_off(self) -> None:
        """The last act of a client, after which it says nothing of any session (A86)."""
        self.carry_over.sign_off()

    def written_down(self, entry: SessionEntry) -> bool:
        """Whether this session goes on without the client, so that its end here says nothing."""
        return self.carry_over.goes_on(entry)

    async def let_carried_go(self, entry: SessionEntry) -> None:
        """The agent does not have a session any more that the last client left (A86).

        Its turn is over and nobody can say how, as when the CLI of an attached session has gone.
        """
        await self.carry_over.end(entry)
        await self._publish_control(entry, self.released_control(entry))

    def queue_is_back(self, session_id: str) -> None:
        """The messages a session had waiting are there again, so nobody is told they are gone."""
        if session_id in self._stale_queues:
            self._stale_queues.remove(session_id)

    async def clear_stale_queues(self) -> None:
        """Tell the gateway that the Up next of every session that lost its messages is empty now.

        The queue of a process that was killed ended with it, and `load` restored the count
        as zero, but a gateway that did not restart still serves the snapshot it was last told:
        entries that answer `not_found` when an app removes them. It is said once, when the link is
        up, because a frame published while it is down is dropped. The summary follows the event,
        as it does for any change to a queue, and does not move the session up the list: nothing
        here is activity.
        """
        if not self._stale_queues or not self.link_up():
            return
        said = 0
        for session_id in list(self._stale_queues):
            entry = self.entries.get(session_id)
            if entry is not None:
                await entry.channel.emit("queue", pending=[])
                await entry.channel.publish_summary(touch=False)
                said += 1
            self._stale_queues.remove(session_id)
        log.info("told the gateway that the queues of the last run are empty", sessions=said)

    async def republish_queues(self) -> None:
        """Say again what is held in the Up next of every session, for a link that has just come up.

        The gateway keeps only the newest `queue` snapshot of a session, in its memory, and history
        carries none, so a gateway that restarted while this daemon went on has lost every one:
        apps that subscribe would see no Up next until the queue next changed. A queue that
        emptied while the link was down is said too, empty, since the frame that said so was
        dropped and the gateway would go on serving the snapshot it had. The event is the one a
        change publishes, and the summary follows it as it does for any change; neither moves the
        session up the list, since saying it again is not activity.
        """
        for session_id, entry in list(self.entries.items()):
            if (entry.queue or session_id in self._unsaid_queues) and (
                self.entries.get(session_id) is entry
            ):
                await entry.channel.emit("queue", pending=self.queue_snapshot(entry))
                await entry.channel.publish_summary(touch=False)
            self._unsaid_queues.discard(session_id)
        # A session that was removed has nothing left to say.
        self._unsaid_queues.intersection_update(self.entries)

    def register_mirrored(self, session: Session, transcript: str | None = None) -> SessionEntry:
        """Adopt a session discovered from an agent transcript on disk."""
        entry = self.entries.get(session.session_id)
        if entry is not None:
            entry.transcript = transcript or entry.transcript
            return entry
        session.device_id = self.device_id
        entry = SessionEntry(
            session=session,
            channel=self._channel(session),
            transcript=transcript,
        )
        self.entries[session.session_id] = entry
        self.registry.upsert_session(session)
        return entry

    def take_back(self, entry: SessionEntry) -> None:
        """Undo `register_mirrored` for a session nobody has been told of or has begun to use."""
        session_id = entry.session.session_id
        if entry.runner is None and entry.session.control == "none":
            self.entries.pop(session_id, None)
            self.registry.delete_session(session_id)

    @property
    def closing(self) -> bool:
        """Whether the daemon is stopping, so nothing new may start."""
        return self._closed

    def note_app_request(self, session_id: str) -> None:
        """An app asked something of this session: it is the person's, whatever else says so."""
        self._app_touched.add(session_id)

    def app_touched(self, session_id: str) -> bool:
        return session_id in self._app_touched

    def begin_close(self) -> None:
        """The daemon is stopping. Its bridges close with it, and their CLIs do not.

        From here no queue is drained, and a bridge that goes is not the CLI exiting: what the
        apps are showing of the session stays, for the process that starts next to go on with
        (A86), instead of recording a stop that never happened.
        """
        self._closed = True
        self.carry_over.begin()

    async def come_to_rest(self) -> None:
        """Give what is being done to a session `LAST_ACTS_WAIT` to come to its end (A86).

        Everything that changes a session by a request holds its lock or its gate. Nothing new
        begins once the daemon is stopping, and the next one goes on from what this one wrote
        down, so that is written when a message is either still to be sent or sent.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + LAST_ACTS_WAIT
        while any(each.lock.locked() or each.gate.locked() for each in self.entries.values()):
            if loop.time() >= deadline:
                log.warning("the daemon stops in the middle of something in a session")
                return
            await asyncio.sleep(BRIDGE_POLL)

    async def close(self) -> None:
        self._closed = True
        await self.carry_over.close()
        await self.idle.stop()
        for watch in list(self._exit_watches.values()):
            watch.cancel()
        self.quiet.clear()
        for entry in list(self.entries.values()):
            await self._cancel_drain(entry)
            if not self.carry_over.keeps(entry):
                # Nobody was left them, so the messages end with the daemon.
                for item in entry.queue:
                    await forget(item)
            await self.shared.leave(entry, kept=self.written_down(entry))
            if entry.runner is not None:
                with contextlib.suppress(Exception):
                    await entry.runner.close()
                self._mark_released(entry)
            await entry.channel.close()

    # ---------------------------------------------------------------- create

    def _check_choices(self, info: AgentInfo, params: dict[str, Any]) -> None:
        """Reject settings outside what this device advertises in `AgentInfo`.

        `permission_mode` and `effort` are closed enumerations (PROTOCOL.md section 8), and an
        unknown value would only surface later as a CLI that refuses to start. `model` stays open:
        model ids are the agents' own and the detected catalogue can lag a new release. An agent
        that advertises no values for a setting has no such setting, so any value for it is
        `unsupported` (A25, PROTOCOL.md 4.2).
        """
        for field_name, allowed in (
            ("permission_mode", info.permission_modes),
            ("effort", info.efforts),
        ):
            value = params.get(field_name)
            if value is None:
                continue
            if not allowed:
                raise RcError("unsupported", f"{info.agent} has no {field_name} setting")
            if value not in {choice.id for choice in allowed}:
                raise RcError("bad_request", f"unknown {field_name} for {info.agent}: {value}")

    async def _speeds_for(self, info: AgentInfo, model: str | None) -> list[Choice]:
        """The tiers one model offers, which `AgentInfo` only carries the union of."""
        if info.agent != "codex" or not info.path:
            return list(info.speeds)
        catalog = await catalog_cache.get(info.path)
        return catalog.speeds_for(model)

    async def _check_speed(self, info: AgentInfo, speed: SpeedSetting, model: str | None) -> None:
        """Reject a tier this agent, or this model, cannot run at (amendment A21).

        A request that never mentioned the key asks for nothing; one that sent
        null asks for the standard speed, which an agent with no tiers refuses
        along with every other value.
        """
        if speed is UNSET:
            return
        if not info.speeds:
            raise RcError("unsupported", f"{info.agent} has no speed tiers")
        if speed is None:
            return
        allowed = await self._speeds_for(info, model)
        if not allowed:
            raise RcError("unsupported", "this model has no faster tier")
        if speed not in {choice.id for choice in allowed}:
            raise RcError("bad_request", f"unknown speed for {info.agent}: {speed}")

    async def create(self, params: dict[str, Any]) -> dict[str, Any]:
        agent = str(params.get("agent") or "")
        info = self.agent_info(agent)
        if not info.available:
            raise RcError("agent_unavailable", f"{agent} is not installed on this device")
        self._check_choices(info, params)
        model = params.get("model") or info.default_model
        speed: SpeedSetting = params.get("speed") if "speed" in params else UNSET
        await self._check_speed(info, speed, model)
        cwd = str(params.get("cwd") or "")
        if not cwd or not Path(cwd).expanduser().is_dir():
            raise RcError("bad_request", f"working directory does not exist: {cwd}")
        cwd = str(Path(cwd).expanduser().resolve())

        first_message = str(params.get("first_message") or "")
        chosen = title_from_text(str(params.get("title") or ""))
        title = chosen or title_from_message(first_message)
        made = (
            await create_worktree(cwd, slugify(title or agent)) if params.get("worktree") else None
        )
        try:
            entry = await self._launch(
                info, params, made.path if made else cwd, title, chosen, model, made is not None
            )
        except BaseException:
            # The session never started in it, and nothing of the person's is there.
            if made is not None and not await remove_worktree(made):
                log.warning("a worktree for a session that did not start was left behind")
            raise
        await entry.channel.set_state("idle")
        if first_message:
            await self._start_turn(entry, first_message, None)
        return {"session": entry.session.to_dict()}

    async def _launch(
        self,
        info: AgentInfo,
        params: dict[str, Any],
        cwd: str,
        title: str,
        chosen: str,
        model: str | None,
        worktree: bool,
    ) -> SessionEntry:
        """Store a new session and start its agent. One whose agent did not start leaves no row.

        The row is written before the runner starts, because what the runner says as it starts
        is stored against it; so a runner that fails takes it back, with its title and anything
        the runner stored, and the apps are told it is gone.
        """
        session = Session(
            session_id=str(uuid.uuid4()),
            device_id=self.device_id,
            agent=info.agent,
            cwd=cwd,
            title=title,
            state="starting",
            origin="remote",
            control="remote",
            model=model,
            permission_mode=params.get("permission_mode") or info.default_permission_mode,
            effort=params.get("effort") or info.default_effort,
            speed=params.get("speed"),
            # A58: a session an app launched is the device's until the person closes it.
            held=True,
        )
        session.git = await session_git(cwd, worktree=worktree)
        entry = SessionEntry(session=session, channel=self._channel(session))
        self.entries[session.session_id] = entry
        self.registry.upsert_session(session)
        if chosen:
            # A title the user typed outranks anything the agent later produces.
            titles.pin(self.registry, session.session_id)

        created = session.session_id
        try:
            entry.runner = await self._build_runner(entry, info, resume=None)
            await entry.runner.start()
        except BaseException as exc:
            await self._abandon(entry, created)
            if isinstance(exc, RcError) or not isinstance(exc, Exception):
                raise
            raise RcError("agent_unavailable", f"could not start {info.agent}: {exc}") from exc
        return entry

    async def _abandon(self, entry: SessionEntry, created: str) -> None:
        """Take back a session whose agent did not start, under the id it was created with and
        any the runner gave it since."""
        runner, entry.runner = entry.runner, None
        if runner is not None:
            with contextlib.suppress(Exception):
                await runner.close()
        await self._remove(entry)
        for session_id in {created, entry.session.session_id}:
            titles.forget(self.registry, session_id)

    async def _build_runner(
        self, entry: SessionEntry, info: AgentInfo, resume: str | None
    ) -> SessionRunner:
        async def on_turn_end() -> None:
            self.schedule_drain(entry)

        async def on_session_id(real_id: str) -> None:
            await self.rekey(entry, real_id)

        runner = await runner_for(
            info.agent,
            RunnerSpec(
                entry=entry,
                info=info,
                resume=resume,
                on_turn_end=on_turn_end,
                on_session_id=on_session_id,
                codex_daemon=self.codex_daemon,
                grok_leader=self.grok_leader,
                claude_sources=self.claude_sources,
            ),
        )
        if isinstance(runner, PiRunner) and self.pi_extensions is not None:
            # The child's extension dials the socket while `start` is still
            # running, so the service has to know whose link it is by then.
            self.pi_extensions.expect(runner)
        return runner

    async def rekey(self, entry: SessionEntry, real_id: str) -> None:
        old_id = entry.session.session_id
        if old_id == real_id:
            return
        self.registry.rekey_session(old_id, real_id)
        titles.rekey(self.registry, old_id, real_id)
        attachments.rekey(old_id, real_id)
        self.entries.pop(old_id, None)
        entry.session.session_id = real_id
        self.entries[real_id] = entry
        await self.publish({"type": "session.removed", "session_id": old_id})
        await entry.channel.publish_summary()

    # ------------------------------------------------------------------ send

    async def send(self, params: dict[str, Any], source: str = "remote") -> dict[str, Any]:
        """Deliver one message. `source` is the trigger it carries (PROTOCOL 5.2).

        Only the scheduler sends anything but `remote`: its prompt is the one
        message the device writes for the person (A35), and it must not cancel
        the very resume it is running.
        """
        session_id = str(params.get("session_id") or "")
        request_id = str(params.get("id") or "")
        entry = self.entry(session_id)
        cached = self.registry.recall_request(session_id, request_id) if request_id else None
        if cached is not None:
            return cached
        if source == "remote":
            line = command_lines.looking(params)
            if line is not None and self._takes_commands(entry):
                looked = await self._look(entry, line, request_id, {"accepted": "sent"})
                if looked is not None:
                    return looked
            # As it arrives, not when it gets through the gate: a person's message that waits
            # behind another request must still cancel a resume that falls due meanwhile.
            await self.resumes.cancelled_by_person(session_id)
        return await self._in_order(
            entry, request_id, lambda arrived: self._send(entry, params, source, arrived)
        )

    async def _in_order(
        self,
        entry: SessionEntry,
        request_id: str,
        run: Callable[[float], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        """Serve one request to a session once per id, after the ones that arrived before it.

        A repeat of an id that is still being served, an app retrying after a timeout, gets the
        outcome of the first and is never served itself: serving it again would deliver the
        message twice (PROTOCOL 2.4). The gate lets one request at a time through to the
        session, in the order they came, so a request that waits for something, a bridge that
        is still dialling back, is not overtaken by the one after it. Both are held for the
        whole of a request, which the session's own lock was not. `run` is told when the request
        arrived, so that what it may wait for is counted from then and not from its turn at the
        gate: a queue of requests that all wait for a bridge that is not coming is refused
        together, not one after another.
        """
        arrived = asyncio.get_running_loop().time()

        async def in_turn() -> dict[str, Any]:
            async with entry.gate:
                return await run(arrived)

        return await self._once(entry, request_id, in_turn)

    async def _once(
        self,
        entry: SessionEntry,
        request_id: str,
        run: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        """Serve one request, or give a repeat of it that comes meanwhile the same outcome."""
        entry.active_at = time.monotonic()
        key = (entry.session.session_id, request_id)
        flying = self._flying.get(key) if request_id else None
        if flying is not None:
            return dict(await asyncio.shield(flying))
        outcome: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        if request_id:
            self._flying[key] = outcome
        try:
            result = await run()
        except asyncio.CancelledError:
            outcome.cancel()
            raise
        except BaseException as exc:
            outcome.set_exception(exc)
            outcome.exception()  # nobody may be waiting, and that is not an error to log
            raise
        else:
            outcome.set_result(result)
            return result
        finally:
            if request_id:
                self._flying.pop(key, None)

    async def _send(
        self, entry: SessionEntry, params: dict[str, Any], source: str, arrived: float
    ) -> dict[str, Any]:
        session_id = str(params.get("session_id") or "")
        request_id = str(params.get("id") or "")
        text = str(params.get("text") or "")
        if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
            raise RcError("too_large", "message text exceeds 64 KiB")
        attachments = params.get("attachments") or []
        if attachments:
            self._check_shared_attachments(entry)
            check_files(attachments)
        mode = str(params.get("mode") or "auto")
        # A43: an edited message comes back under the `ts` its queue entry had.
        # It never decides whether the message queues; `mode` does.
        queue_ts = queue_ts_from(params)

        # Before the lock: the bridge it waits for registers under it.
        await self._await_terminal(entry, arrived)
        command = await self._command_in(entry, params) if source == "remote" else None
        waits = partial(self._enqueue, entry, request_id, text, attachments, source, command)
        async with entry.lock:
            self._refuse_at_the_stop()
            if source == "resume" and await self.waits_for_update(entry):
                # An update was accepted while this was on its way.
                raise Updating
            if entry.shared is not None:
                if command is None:
                    result = await self._send_shared(
                        entry, mode, request_id, text, attachments, source, queue_ts
                    )
                else:
                    result = await self.shared.commands.send(
                        entry, command, mode, request_id, queue_ts, waits
                    )
                if request_id:
                    self.registry.remember_request(session_id, request_id, result)
                return result
            if entry.session.control == "terminal":
                if not self._edit_waits(entry, mode, queue_ts):
                    raise RcError("conflict", self._terminal_conflict_message(entry))
                # A43: the edited words go back where they waited, and go out with the rest of
                # the queue once the device has the session again (A64).
                result = await waits(queue_ts)
                if request_id:
                    self.registry.remember_request(session_id, request_id, result)
                return result
            taking = entry.session.control == "none"
            if entry.runner is None:
                await self._resume(entry, taking=taking)
            elif taking:
                await self._hold(entry)
            runner = entry.runner
            assert runner is not None
            # Amendment A15: the send is going through, so the session is not
            # archived any more even when the message only joins the queue.
            await entry.channel.revive()
            if mode == "auto":
                # A turn's end drains from a task of its own, so a message the
                # turn held may not have gone yet; it goes before this one.
                await self._drain_queue_locked(entry)
            elif mode == "interrupt" and runner.busy:
                await runner.interrupt()
                runner = self._running(entry)
                # Claude Code can be at work again, on what it had not read yet (A84). This one is
                # next after that, whatever else waits.
                queue_ts = ahead(entry.queue)
                if command is not None:
                    # The queue runs it, so that the answer does not wait until it is through.
                    mode = "queue"
            # A command is never steered (A85), and the resume prompt, which is the device's own,
            # never steers Claude Code (A35).
            steers = command is None and (source != "resume" or entry.session.agent != "claude")

            if mode == "queue":
                # An explicit queue request always queues, even when idle: the
                # app told the user their message would wait its turn.
                result = await waits(queue_ts)
            elif agent_idle(runner):
                if command is not None:
                    await self._run_command(entry, command, request_id)
                else:
                    await self._start_turn(entry, text, attachments, request_id, source)
                result = {"accepted": "sent"}
            elif steers and await self._steer(runner, text, attachments, request_id):
                result = {"accepted": "steered"}
            else:
                result = await waits(queue_ts)
            if mode == "queue" and agent_idle(runner):
                if command is None:
                    await self._drain_queue_locked(entry)
                else:
                    # It can take minutes, and an app keeps the words of an edited entry in its
                    # field until it is answered.
                    self.schedule_drain(entry)

        if request_id:
            self.registry.remember_request(session_id, request_id, result)
        return result

    async def _start_turn(
        self,
        entry: SessionEntry,
        text: str,
        attachments: list[dict[str, Any]] | None,
        request_id: str = "",
        source: str = "remote",
    ) -> None:
        """Start a turn for a message an app sent, under that request's own id.

        Amendment A12: the app has already drawn the bubble under the id it
        chose, so the device's `user_message` has to arrive under the same one
        or the message appears twice.
        """
        runner = self._running(entry)
        if source != "resume":
            # A session is named after something somebody said, and the resume
            # prompt is the device's own sentence (A35, 7.2).
            await titles.from_prompt(entry.channel, text, attachments)
        await runner.send(text, attachments, source=source, block_id=request_id or None)

    @staticmethod
    def _running(entry: SessionEntry) -> SessionRunner:
        """The session's runner, for what may have waited for the turn before it to stop."""
        if entry.runner is None:
            raise RcError("agent_unavailable", "the session is not running")
        if entry.channel.closing:
            # The close stopped that turn.
            raise RcError("conflict", "the session was closed")
        return entry.runner

    async def _send_shared(
        self,
        entry: SessionEntry,
        mode: str,
        request_id: str,
        text: str,
        attachments: list[dict[str, Any]],
        source: str,
        queue_ts: int | None,
    ) -> dict[str, Any]:
        """A message for a session a terminal CLI shares with the device (A10, A51).

        `auto` steers a turn the CLI is running, when the CLI runs the device's
        turn hooks; every other message, a steer the session cannot take, and
        the resume prompt of A35, which is the device's and never steers, goes
        in now if the CLI is idle and waits its turn otherwise (A19).
        """
        steering = self.shared.steering(entry, source)
        steers = mode == "auto" and source != "resume"
        if steers and await self._steer(steering, text, attachments, request_id):
            return {"accepted": "steered"}
        return await self.shared.send(
            entry, request_id, text, attachments, source, queue_ts, mode=mode
        )

    @staticmethod
    async def _steer(
        target: Steerable, text: str, attachments: list[dict[str, Any]], request_id: str
    ) -> bool:
        """Steer the running turn with the whole message, files included (A14).

        A runner that cannot take files into a running turn is not asked to
        steer a message that has any: it is queued instead, so its files reach
        the agent with its words when the turn ends rather than never.
        """
        if not target.supports_steer:
            return False
        block_id = request_id or None
        if not attachments:
            return await target.steer(text, block_id)
        if isinstance(target, AttachmentSteering):
            return await target.steer_with_attachments(text, attachments, block_id)
        return False

    def _check_shared_attachments(self, entry: SessionEntry) -> None:
        """Refuse files a shared session's attachment cannot hand its agent (4.2, A49)."""
        if self._is_shared(entry) and not self._agent_flag(entry, "shared_attachments"):
            raise RcError("unsupported", "attachments cannot be delivered to a terminal session")

    def _terminal_conflict_message(self, entry: SessionEntry) -> str:
        """Only offer "take over" when this agent can actually be taken over.

        An agent whose plugin words the refusal itself says what it knows of the terminal (A64).
        """
        own = terminal_conflict(entry.session.agent)
        if own is not None:
            return own
        try:
            info = self.agent_info(entry.session.agent)
        except RcError:
            return "controlled by the terminal on this device"
        if "takeover" in info.capabilities:
            return "controlled by terminal; take over first"
        return "controlled by the terminal on this device; stop it there to continue here"

    def _edit_waits(self, entry: SessionEntry, mode: str, queue_ts: int | None) -> bool:
        """Whether a send to a session a terminal holds puts an edited queued message back.

        A message queued for a session the device holds waits while a terminal has it (A64), and
        stays editable meanwhile: the edit comes back with `mode: "queue"` and its `queue_ts`
        (A43). Any other send to such a session is refused.
        """
        return mode == "queue" and queue_ts is not None and self.holds(entry)

    async def _enqueue(
        self,
        entry: SessionEntry,
        request_id: str,
        text: str,
        attachments: list[dict[str, Any]],
        source: str,
        command: CommandLine | None,
        queue_ts: int | None,
    ) -> dict[str, Any]:
        """Hold a message until the turn boundary, keeping its attachments.

        The item's id is the app's request id where there is one, and it is
        also the id its `user_message` carries when the queue drains, so the
        bubble the app drew on sending is the one that is filled in later. An
        edited message is held where it was taken out from (A43). One that is a
        command is an entry like any other, and runs when its turn comes (A85).
        """
        queued_id = request_id or str(uuid.uuid4())
        item: dict[str, Any] = {
            "id": queued_id,
            "text": text,
            "attachments": attachments,
            "source": source,
        }
        if command is not None:
            item["command"] = command
        hold(entry.queue, item, queue_ts)
        await entry.channel.publish_queue(self.queue_snapshot(entry))
        return {"accepted": "queued", "queued_id": queued_id}

    def queue_snapshot(self, entry: SessionEntry) -> list[dict[str, Any]]:
        """The wire form of the queue: files stay on the device, only their count goes (A43)."""
        return [snapshot_entry(item) for item in entry.queue]

    def waiting_uploads(self) -> set[str]:
        """The uploads that held messages name, which no sweep may take from them (A78)."""
        return {name for item in self._waiting() for name in upload_ids(item["attachments"] or [])}

    def waiting_files(self) -> set[str]:
        """Where the files are that messages held for a terminal wrote already."""
        return {file.path for item in self._waiting() for file in item.get("written") or []}

    def _waiting(self) -> Iterator[dict[str, Any]]:
        for entry in list(self.entries.values()):
            yield from list(entry.queue)
            if entry.shared is not None:
                yield from list(entry.shared.steers)

    def schedule_drain(self, entry: SessionEntry) -> None:
        """Hand the queue its next message from a task of the session's own.

        What ends a turn, and the transcript read that says a terminal's turn
        ended, never wait for a drain: the send holding the session's lock may
        be waiting on that very turn's end (an interrupt), and a settings change
        typed into a terminal holds the lock until the reader confirms it. One
        drain runs per session at a time; asked again meanwhile, it goes round
        once more when it is done (A43). What is due once the client stops is the
        next one's to do (A86).
        """
        entry.drain_due = True
        if entry.drainer is not None and not entry.drainer.done():
            return
        entry.drainer = asyncio.get_running_loop().create_task(
            self._drain(entry), name="session-drain"
        )

    async def _drain(self, entry: SessionEntry) -> None:
        """The drain task: the oldest held message, under the lock a send takes.

        One the person sends meanwhile waits until the agent is busy with this
        one, so nothing overtakes it while its files are written (A43). A
        failure is reported by type alone; what it says may name a file.
        """
        while entry.drain_due and not await self._drain_waits(entry):
            async with entry.lock:
                # Asked again: an update may have been accepted while this waited for the lock.
                if await self._drain_waits(entry):
                    return
                entry.drain_due = False
                try:
                    await self._drain_once(entry)
                except Exception as exc:
                    log.warning("draining a session's queue failed", error=type(exc).__name__)

    async def _drain_waits(self, entry: SessionEntry) -> bool:
        """Whether the next message is left for later: for the next client, or for an update (A86).

        One that went in as the client stops would be cut off at once.
        """
        return self._closed or await self.waits_for_update(entry)

    async def _drain_once(self, entry: SessionEntry) -> None:
        if self.entries.get(entry.session.session_id) is not entry:
            # The session is gone, and its queue went with it.
            return
        if entry.shared is not None:
            await self.shared.drain_locked(entry)
        else:
            await self._drain_queue_locked(entry)

    @staticmethod
    async def _cancel_drain(entry: SessionEntry) -> None:
        drainer, entry.drainer = entry.drainer, None
        entry.drain_due = False
        if drainer is None or drainer.done() or drainer is asyncio.current_task():
            return
        drainer.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await drainer

    async def _drain_queue_locked(self, entry: SessionEntry) -> None:
        """Launch the oldest queued message if the agent is idle; the caller holds the lock.

        A command that starts no turn has no end that asks for the next one, so the queue goes on
        behind it at once, unless the agent is at work then (A85).

        A session a terminal took while messages waited lost its process and kept them; once it is
        the device's again, it opens again for them as it would for a message (A58, A64).
        """
        if self._reopens_for_queue(entry):
            await self._resume(entry)
        while (item := self._take_queued(entry)) is not None:
            await self._send_queued(entry, item)
            if item.get("command") is None:
                return

    def _reopens_for_queue(self, entry: SessionEntry) -> bool:
        """Whether messages wait for a session the device holds and runs no process for."""
        session = entry.session
        return (
            bool(entry.queue)
            and entry.runner is None
            and entry.shared is None
            and session.control == "remote"
            and self.holds(entry)
            and not entry.channel.closing
        )

    def _take_queued(self, entry: SessionEntry) -> dict[str, Any] | None:
        """The next held message, unless a turn runs or the session is being closed (A39).

        Nor while a terminal holds the session: the messages wait until it is the device's again.
        """
        if not entry.queue or entry.runner is None or not agent_idle(entry.runner):
            return None
        if entry.session.control == "terminal" or entry.channel.closing:
            return None
        return entry.queue.pop(0)

    async def _send_queued(self, entry: SessionEntry, item: dict[str, Any]) -> None:
        await entry.channel.publish_queue(self.queue_snapshot(entry))
        runner = entry.runner
        if runner is None:
            return
        if item.get("command") is not None:
            await command_lines.run(entry.channel, item, partial(self._run_held, runner, item))
            return
        try:
            await runner.send(
                str(item["text"]),
                item.get("attachments") or None,
                # A resume that had to wait for a turn is still a resume (A35);
                # anything else went into the queue as the person's message.
                source="resume" if item.get("source") == "resume" else "queue",
                block_id=str(item["id"]),
            )
        except RcError as exc:
            await entry.channel.error(exc.message, code=exc.code)

    @staticmethod
    async def _run_held(runner: SessionRunner, item: dict[str, Any]) -> None:
        """Run a held command by the name this process has for it: a terminal had its own (A80)."""
        held: CommandLine = item["command"]
        line = command_lines.offered(runner.agent, await runner.commands(), held) or held
        await runner.command(line.name, line.argument, str(item["id"]))

    async def _resume(self, entry: SessionEntry, *, taking: bool = False) -> None:
        """Reconnect a `control: "none"` session before sending to it.

        `taking` makes it the device's (A58), once no terminal was found in it: a message that is
        refused, or whose agent does not start, has not reached the session, and takes nothing.
        """
        info = self.agent_info(entry.session.agent)
        if not info.available:
            raise RcError("agent_unavailable", f"{entry.session.agent} is not installed")
        await has_left(entry)
        runner = await self._build_runner(entry, info, resume=entry.session.session_id)
        if not (isinstance(runner, GrokRunner) and runner.attached):
            await self._refuse_held(entry)
        held = entry.session.held
        entry.session.held = held or taking
        if entry.runner is not None:
            # Codex's daemon loaded the thread while the look went on, and its service joined it.
            await self._settle_control(entry)
            return
        # A Codex thread speaks the moment it is resumed, and the daemon service
        # finds the session for its words through the entry: the runner goes
        # there first, as the service's own attach puts it, or a word in that
        # window starts a second runner and is taken for a terminal (A70).
        filed_first = isinstance(runner, CodexDaemonSession)
        if filed_first:
            entry.runner = runner
        try:
            await runner.start()
        except Exception as exc:
            if filed_first and entry.runner is runner:
                entry.runner = None
            entry.session.held = held
            raise RcError("agent_unavailable", f"could not resume the session: {exc}") from exc
        if self.entries.get(entry.session.session_id) is not entry:
            # Deleted while the agent started: nobody could end it any more.
            await runner.close()
            raise RcError("not_found", "the session was deleted")
        entry.runner = runner
        entry.active_at = time.monotonic()
        await self._settle_control(entry)
        await entry.channel.set_state("idle")
        await entry.channel.notice("info", "resumed this session from its transcript")

    async def look_for_terminal(self, entry: SessionEntry) -> None:
        """Make a session that is being opened the terminal's when one is in it (A81).

        The scans follow the newest sessions alone, and a terminal can sit in one for weeks that
        nobody has said a word in; from here on the mirror follows it until the terminal lets go.
        What the leader serves has its own table. The caller publishes it.
        """
        session, control = entry.session, entry.session.control
        if entry.runner is not None or entry.shared is not None or control == "terminal":
            return
        if session.agent == "grok" and self.grok_leader is not None:
            leader = self.grok_leader
            if not leader.attempted or leader.knows(session.session_id):
                return
        # Nothing starts here, so one that cannot be told now is looked at again before it does.
        with contextlib.suppress(TerminalNotReady):
            found = await self._terminal_found(entry)
            if not found.held or session.origin == "remote":
                return
            # A message can have started a process of the device's while the look went on.
            if entry.runner is None and entry.shared is None and session.control == control:
                _note_terminal(entry, found)
                session.control, session.state = "terminal", "readonly"

    async def _refuse_held(self, entry: SessionEntry) -> None:
        """Refuse what would resume a session that a terminal turns out to have open (A81)."""
        found = await self._terminal_found(entry)
        if not found.held:
            return
        # The mirror follows no session an app started, so nothing would say that the terminal has
        # let go of one: it stays as it is, and the next message asks again.
        if entry.session.origin != "remote":
            _note_terminal(entry, found)
            await self.terminal_holds(entry, True)
        raise RcError("conflict", self._terminal_conflict_message(entry))

    async def _terminal_found(self, entry: SessionEntry) -> Holding:
        """The terminal that has a session open which nothing here follows, as its agent tells it.

        `TerminalNotReady` when nobody can tell.
        """
        session, daemon = entry.session, self.codex_daemon
        if session.agent == "codex" and daemon is not None and daemon.ready:
            look = daemon.terminal_holding(session.session_id, entry.transcript)
        else:
            look = terminal_holding(session.agent, session.session_id, entry.transcript)
        found = await _promptly(look)
        if found is None or found.held is None:
            raise _untold()
        return found

    def in_a_terminal_of_its_own(self, entry: SessionEntry) -> bool:
        """Whether a terminal has the session that no service of its agent's knows of (A81).

        The mirror found it by who writes the session's file, and lets go of it the same way.
        """
        return (
            entry.session.control == "terminal"
            and entry.session.origin != "remote"
            and entry.runner is None
            and entry.transcript is not None
        )

    async def _await_terminal(self, entry: SessionEntry, arrived: float) -> None:
        """Never resume a session a live terminal CLI holds: wait for its bridge, or refuse.

        Resuming starts a second Claude on the transcript the terminal's CLI is writing. A CLI
        the shim started is not attached for a moment after the daemon restarts, until its
        bridge dials back, and a send that was held for the daemon, or came in just after it,
        would find the session held by nobody and do exactly that. So a session a live CLI
        holds waits up to `BRIDGE_WAIT` for the bridge, counted from when the request arrived,
        and the send then goes through it. One whose bridge does not come is refused as
        retryable, and one that never will have a bridge, a CLI the shim did not start, as the
        terminal's, as it always was. A session the scan already shows as the terminal's is not
        looked up: it is refused as it always was.

        One the last client left is waited for first, whoever its agent is (A86).
        """
        await self.carry_over.back(entry, arrived + BRIDGE_WAIT)
        session = entry.session
        if session.agent != "claude" or entry.shared is not None or entry.runner is not None:
            return
        if session.control == "terminal":
            # The scan has already found its CLI, and a send to such a session has its own answer.
            return
        holder = await self._terminal_holder(session.session_id)
        if holder is None:
            return
        if not holder.attachable:
            raise RcError("conflict", self._terminal_conflict_message(entry))
        log.info("a send is waiting for the bridge of the terminal that holds its session")
        if not await self._bridge_registers(entry, arrived + BRIDGE_WAIT):
            log.warning("the bridge of a terminal that holds a session did not register in time")
            raise TerminalNotReady(BRIDGE_PENDING)

    async def _terminal_holder(self, session_id: str) -> Holder | None:
        """The live terminal CLI that is in this session, if there is one.

        Claude Code's own record of a CLI, the session its argv resumed and what its hook last
        said name it, the later word of them deciding when they differ (`TerminalBindings.refine`).
        It raises `TerminalNotReady` when the process table could not be read.
        """
        from ..agents.claude.holders import scan_holders

        found = await _promptly(scan_holders(cwds=False))
        scan = self.bindings.refine(found) if found is not None else None
        if scan is None or not scan.complete:
            # Not being able to read the process table is not the same as nobody holding the
            # session, and resuming on a guess is what this exists to prevent.
            raise _untold()
        return next((holder for holder in scan.holders if holder.session_id == session_id), None)

    @staticmethod
    async def _bridge_registers(entry: SessionEntry, deadline: float) -> bool:
        """Whether a bridge attaches to this session by `deadline`, on the event loop's clock."""
        loop = asyncio.get_running_loop()
        while entry.shared is None:
            left = deadline - loop.time()
            if left <= 0:
                return False
            await asyncio.sleep(min(BRIDGE_POLL, left))
        return True

    # -------------------------------------------------------------- controls

    async def _reachable(self, params: dict[str, Any], card: str = "") -> SessionEntry:
        """The session a control is for, once what it goes through has dialled this client (A86).

        `card` is the request id of the approval or the question it answers.
        """
        entry = self.entry(str(params.get("session_id") or ""))
        now = asyncio.get_running_loop().time()
        await self.carry_over.back(entry, now + BRIDGE_WAIT, card)
        return entry

    async def stop(self, params: dict[str, Any]) -> dict[str, Any]:
        entry = await self._reachable(params)
        if self._is_shared(entry):
            if not self._agent_flag(entry, "shared_interrupt"):
                raise RcError("unsupported", "stop it in the terminal")
            if entry.shared is not None and entry.session.agent == "claude":
                # A42: a channel cannot interrupt, so the device presses
                # Escape in the terminal the shim owns instead.
                await self.shared.stop(entry)
                return {}
        if entry.runner is not None:
            await entry.runner.interrupt()
        return {}

    @staticmethod
    def _is_shared(entry: SessionEntry) -> bool:
        """A session a live CLI owns and the device is attached to (A10 4.4)."""
        return entry.shared is not None or entry.session.control == "shared"

    def _agent_flag(self, entry: SessionEntry, name: str) -> bool:
        try:
            return bool(getattr(self.agent_info(entry.session.agent), name))
        except RcError:
            return False

    async def approve(self, params: dict[str, Any]) -> dict[str, Any]:
        entry = await self._reachable(params, str(params.get("request_id") or ""))
        if entry.shared is not None:
            message = params.get("message")
            return await self.shared.approve(
                entry,
                str(params.get("request_id") or ""),
                str(params.get("option_id") or ""),
                message if isinstance(message, str) else None,
            )
        if entry.runner is None:
            raise RcError("conflict", "the session is not running")
        ok = await entry.runner.approve(
            str(params.get("request_id") or ""),
            str(params.get("option_id") or ""),
            params.get("message"),
        )
        if not ok:
            raise RcError("not_found", "that approval is no longer pending")
        return {}

    async def answer(self, params: dict[str, Any]) -> dict[str, Any]:
        answers = params.get("answers")
        if not isinstance(answers, dict):
            raise RcError("bad_request", "answers must be an object")
        entry = await self._reachable(params, str(params.get("request_id") or ""))
        if entry.shared is not None:
            # Amendment A20: the question the CLI's own dialog is showing.
            return await self.shared.answer(entry, str(params.get("request_id") or ""), answers)
        if entry.runner is None:
            raise RcError("conflict", "the session is not running")
        ok = await entry.runner.answer(str(params.get("request_id") or ""), answers)
        if not ok:
            raise RcError("not_found", "that question is no longer pending")
        return {}

    async def set_options(self, params: dict[str, Any]) -> dict[str, Any]:
        entry = await self._reachable(params)
        info = self.agent_info(entry.session.agent)
        self._check_choices(info, params)
        model = params.get("model")
        permission_mode = params.get("permission_mode")
        effort = params.get("effort")
        # A55: a name that is refused is refused before anything is applied.
        title = rename.requested(params)
        # A `speed` of null is a session going back to the standard tier, so
        # only the key's absence means "leave it alone" (amendment A21).
        speed: SpeedSetting = params.get("speed") if "speed" in params else UNSET
        await self._check_speed(info, speed, model or entry.session.model)
        if self._is_shared(entry):
            await self._set_shared(entry, info, model, permission_mode, effort, speed)
            if entry.session.agent == "claude":
                # A40: the typist published what the transcript says the CLI
                # took, which for a capped effort is lower than the level asked.
                model = effort = None
        if entry.runner is not None:
            await entry.runner.apply_settings(model, permission_mode, effort, speed)
        meta: dict[str, Any] = {} if speed is UNSET else {"speed": speed}
        for key, value in (
            ("model", model),
            ("permission_mode", permission_mode),
            ("effort", effort),
        ):
            if value is not None:
                meta[key] = value
        await entry.channel.set_meta(**meta)
        if title is not None:
            # A55: the name goes last. It is the agent's own, so it is asked for
            # there, and the reply carries the name the agent now holds.
            await rename.apply(self, entry, title)
        return {"session": entry.session.to_dict()}

    async def _set_shared(
        self,
        entry: SessionEntry,
        info: AgentInfo,
        model: str | None,
        permission_mode: str | None,
        effort: str | None,
        speed: SpeedSetting,
    ) -> None:
        """Apply what the attachment can, and refuse what the terminal keeps.

        `shared_settings_keys` names the settings an agent's attachment can
        change; absent, it can change all four (A40, 4.2). What it cannot is
        still the terminal's, which is what an app draws as a value (A17).
        """
        asked = {
            "model": model,
            "permission_mode": permission_mode,
            "effort": effort,
            "speed": None if speed is UNSET else speed,
        }
        wanted = {key for key, value in asked.items() if value is not None}
        if speed is not UNSET:
            wanted.add("speed")
        if not wanted:
            return
        allowed = set(info.shared_settings_keys or asked) if info.shared_settings else set()
        if wanted - allowed:
            raise RcError("unsupported", "change it in the terminal")
        if entry.session.agent == "claude":
            # A40: the device types the change into the terminal and answers
            # only once the transcript says the CLI took it.
            await self.shared.set_settings(entry, model, effort)

    # ------------------------------------------------------------- commands

    def _takes_commands(self, entry: SessionEntry) -> bool:
        return "commands" in self.agent_info(entry.session.agent).capabilities

    def _check_commands_capability(self, entry: SessionEntry) -> None:
        if not self._takes_commands(entry):
            raise RcError("unsupported", f"{entry.session.agent} takes no commands from here")

    async def commands(self, params: dict[str, Any]) -> dict[str, Any]:
        """What the session offers now (A27): the live process's list, or what is
        known without starting one, and the device's own two (A82)."""
        entry = self.entry(str(params.get("session_id") or ""))
        self._check_commands_capability(entry)
        return {"commands": [command.to_dict() for command in await self._offered(entry)]}

    async def _offered(self, entry: SessionEntry) -> list[Command]:
        return own_commands.offered(self.shared.takes(entry, await self.agents_commands(entry)))

    async def agents_commands(self, entry: SessionEntry) -> list[Command]:
        """The agent's own, without the device's two."""
        if entry.runner is not None:
            return await entry.runner.commands()
        return await offline_commands(entry.session.agent, self._commands_spec(entry))

    def _commands_spec(self, entry: SessionEntry) -> CommandsSpec:
        return CommandsSpec(
            entry.session,
            path=self.agent_info(entry.session.agent).path,
            claude_sources=self.claude_sources,
            codex_daemon=self.codex_daemon,
        )

    async def command(self, params: dict[str, Any]) -> dict[str, Any]:
        """Run one slash command (A27). Same gates as `send`, and refused while a turn is shown.

        One that needs no turn has neither: it runs beside a turn and a terminal, and
        whatever else the session is being asked. It only looks, so it leaves a scheduled
        resume standing, which every other command cancels (A82).
        """
        session_id = str(params.get("session_id") or "")
        request_id = str(params.get("id") or "")
        entry = self.entry(session_id)
        cached = self.registry.recall_request(session_id, request_id) if request_id else None
        if cached is not None:
            return cached
        self._check_commands_capability(entry)
        name = own_commands.command_name(params)
        if not name:
            raise RcError("bad_request", "name is required")
        command = CommandLine(name, str(params.get("argument") or "").strip() or None)
        looked = await self._look(entry, command, request_id, {})
        if looked is not None:
            return looked
        await self.resumes.cancelled_by_person(session_id)
        return await self._in_order(
            entry, request_id, lambda arrived: self._command(entry, command, request_id, arrived)
        )

    async def _look(
        self, entry: SessionEntry, asked: CommandLine, request_id: str, reply: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Answer a command that needs no turn (A82); None when what is asked for is not one."""
        listed = await self.agents_commands(entry)
        found = command_lines.find(own_commands.offered(listed), asked.name)
        if found is None or not found.anytime:
            return None
        if asked.argument:
            raise command_lines.takes_no_words(found)
        name = found.name
        return await self._once(
            entry, request_id, lambda: self._report(entry, name, request_id, listed, reply)
        )

    async def _command_in(self, entry: SessionEntry, params: dict[str, Any]) -> CommandLine | None:
        """The command of the session's that a message is the line of (A85), if it is one.

        Only a text that looks like a line costs a look at the list, which can start a CLI.
        """
        line = command_lines.in_message(params)
        if line is None or not self._takes_commands(entry):
            return None
        agent, listed = entry.session.agent, await self._offered(entry)
        if entry.shared is not None and command_lines.unlisted(listed):
            # Words go to the model there, and nobody can tell a command from them now.
            return command_lines.named(agent, listed, line)
        return command_lines.offered(agent, listed, line)

    async def _report(
        self,
        entry: SessionEntry,
        name: str,
        request_id: str,
        listed: list[Command],
        reply: dict[str, Any],
    ) -> dict[str, Any]:
        """Answer a command that needs no turn (A82): the agent's own of that name, or the
        device's."""
        block_id = request_id or str(uuid.uuid4())
        if any(command.name == name for command in listed) and entry.runner is not None:
            await entry.runner.command(name, None, block_id)
        else:
            await report(entry.channel, name, block_id, partial(self._own, entry, name, listed))
        if request_id:
            self.registry.remember_request(entry.session.session_id, request_id, reply)
        return reply

    async def _own(
        self, entry: SessionEntry, name: str, listed: list[Command]
    ) -> tuple[str, str | None]:
        agent = entry.session.agent
        if name == "status":
            attached = entry.shared.attachment.claude_version if entry.shared is not None else None
            return own_commands.status_text(entry.session, self.agent_info(agent), attached), None
        told = None
        if entry.runner is None:
            told = await offline_skills(agent, self._commands_spec(entry))
        return told or own_commands.skills_text(listed), None

    async def _run_command(
        self, entry: SessionEntry, command: CommandLine, request_id: str
    ) -> None:
        """Run a command in a session the device drives, whose agent is idle."""
        block_id = request_id or str(uuid.uuid4())
        await self._running(entry).command(command.name, command.argument, block_id)

    async def _command(
        self, entry: SessionEntry, command: CommandLine, request_id: str, arrived: float
    ) -> dict[str, Any]:
        """Run a command now, or hold it behind what goes before it (A85).

        An app sends one this way while it sees no turn. What it cannot see, a compaction in a
        terminal or a message about to go out, is no reason to refuse.
        """
        session_id = entry.session.session_id
        await self._await_terminal(entry, arrived)
        async with entry.lock:
            self._refuse_at_the_stop()
            if entry.shared is None:
                if entry.session.control == "terminal":
                    raise RcError("conflict", self._terminal_conflict_message(entry))
                if entry.runner is None:
                    await self._resume(entry)
            if self._something_before(entry):
                if entry.session.turn is not None:
                    raise RcError("conflict", "wait for the turn to finish")
                await self._hold_command(entry, command, request_id)
            elif entry.shared is not None:
                # A40: a Claude channel carries no commands, so the device types
                # this one into the terminal instead, under the same lock.
                await self.shared.commands.type(entry, command, request_id)
            else:
                await entry.channel.revive()
                await self._run_command(entry, command, request_id)
        result: dict[str, Any] = {}
        if request_id:
            self.registry.remember_request(session_id, request_id, result)
        return result

    def _refuse_at_the_stop(self) -> None:
        """Refuse what gets a session's lock once the client stops: no record may have it (A86)."""
        if self._closed:
            raise Stopping

    def _something_before(self, entry: SessionEntry) -> bool:
        """Whether a command has to wait, for what is held already or for an agent at work."""
        if entry.shared is not None:
            return self.shared.commands.something_before(entry)
        return bool(entry.queue) or not agent_idle(self._running(entry))

    async def _hold_command(
        self, entry: SessionEntry, command: CommandLine, request_id: str
    ) -> None:
        """Hold a command as one sent with `mode: "queue"`, unless it is known not to run."""
        listed = await self.agents_commands(entry)
        line = command_lines.named(entry.session.agent, listed, command)
        waits = partial(self._enqueue, entry, request_id, line.text, [], "remote", line)
        if entry.shared is not None:
            await self.shared.commands.send(entry, line, "queue", request_id, None, waits)
            return
        await entry.channel.revive()
        await waits(None)
        self.schedule_drain(entry)

    async def history(self, params: dict[str, Any]) -> dict[str, Any]:
        """One page of stored events (6.4); with `brief`, tool calls cut short (A60)."""
        session_id = str(params.get("session_id") or "")
        self.entry(session_id)
        before_seq = _as_int(params.get("before_seq"), "before_seq")
        after_seq = _as_int(params.get("after_seq"), "after_seq")
        if before_seq is not None and after_seq is not None:
            raise RcError("bad_request", "before_seq and after_seq are mutually exclusive")
        limit = _as_int(params.get("limit"), "limit") or 200
        brief = params.get("brief", False)
        if not isinstance(brief, bool):
            raise RcError("bad_request", "brief must be a boolean")
        events, has_more = self.registry.history(session_id, before_seq, limit, after_seq)
        if brief:
            events = [brief_event(event) for event in events]
        return {"events": events, "has_more": has_more}

    async def block(self, params: dict[str, Any]) -> dict[str, Any]:
        session_id = str(params.get("session_id") or "")
        self.entry(session_id)
        event = self.registry.block(session_id, str(params.get("block_id") or ""))
        if event is None:
            raise RcError("not_found", "unknown block")
        return {"event": event}

    async def queue_remove(self, params: dict[str, Any]) -> dict[str, Any]:
        entry = self.entry(str(params.get("session_id") or ""))
        queued_id = str(params.get("queued_id") or "")
        removed = [item for item in entry.queue if item["id"] == queued_id]
        if not removed:
            raise RcError("not_found", "that message is not queued")
        entry.queue = [item for item in entry.queue if item["id"] != queued_id]
        for item in removed:
            await forget(item)
        await entry.channel.publish_queue(self.queue_snapshot(entry))
        return {}

    async def archive(self, params: dict[str, Any]) -> dict[str, Any]:
        """Close a session the device drives or holds, then archive it (amendments A39, A58).

        A held session with no process running — let go of while idle, or
        restored after a restart — is closed all the same: Close is what ends
        the device's hold on it. `archived: false` only clears the flag; the
        session comes back to life through the paths A15 names.
        """
        entry = self.entry(str(params.get("session_id") or ""))
        archived = bool(params.get("archived"))
        if archived and entry.carried is not None:
            # Its turn goes on in the agent's own service, which has to have it to end it (A86).
            await self._reachable(params)
        if archived and entry.runner is None and not holds_terminal(entry):
            # A Take over or a message may be starting the agent, which is this close's to end too.
            async with entry.lock:
                pass
        if archived and holds_terminal(entry) and await close_terminal(self, entry):
            # A61: the terminal's CLI was ended first; a refusal changes nothing at all.
            return {"session": entry.session.to_dict()}
        if archived:
            async with entry.closes:
                if entry.runner is not None or self.holds(entry):
                    await self._close_session(entry)
                    return {"session": entry.session.to_dict()}
        entry.session.archived = archived
        await entry.channel.publish_summary()
        return {"session": entry.session.to_dict()}

    async def _close_session(self, entry: SessionEntry) -> None:
        """End what the device holds for the agent, then say so once (A39).

        The session is marked as being closed before anything is asked of the
        agent, so its last words — a turn ending, a status going idle — cannot
        take it back out of the Archive, and the end of the interrupted turn
        drains nothing: the messages held for the session are discarded with
        it, files and all, rather than started as the turn the close is there
        to end. Everything else is one publish at the end: the row goes from
        working to closed and archived in a single step, whether or not the
        agent went quietly.
        """
        runner = entry.runner
        entry.channel.closing = True
        try:
            # A drain under way would hand its message to an agent the close is
            # about to end, and say so on the archived session. It is stopped,
            # and the files it was writing are taken back (`attachments.store`).
            await self._cancel_drain(entry)
            if runner is not None:
                await self._shutdown(entry, runner)
        except Exception as exc:
            log.warning("closing a session failed", error=str(exc)[:200])
        finally:
            entry.runner = None
            entry.session.held = False
            entry.session.archived = True
            entry.session.control = "none"
            entry.session.state = "stopped"
            entry.session.state_detail = None
            entry.session.turn = None
            held, entry.queue = entry.queue, []
            entry.channel.closing = False
        self._mark_released(entry)
        for item in held:
            await forget(item)
        if held:
            await entry.channel.publish_queue(self.queue_snapshot(entry))
        await entry.channel.publish_summary()

    @staticmethod
    def _mark_released(entry: SessionEntry) -> None:
        """A terminal session the device has let go of is read on from here.

        Its runner published everything the transcript holds so far; the
        mirror that takes the session back must not publish it again.
        """
        if entry.session.origin != "remote":
            offsets.mark_end(entry.channel.registry, entry.session.session_id, entry.transcript)

    @staticmethod
    async def _shutdown(entry: SessionEntry, runner: SessionRunner) -> None:
        """Stop the work, then end the session for good, whether or not the work stopped."""
        deadline = asyncio.get_running_loop().time() + CLOSE_TIMEOUT
        if runner.busy:
            with contextlib.suppress(Exception):
                async with asyncio.timeout_at(deadline):
                    await runner.interrupt()
        await let_go(entry, runner, deadline)

    async def delete(self, params: dict[str, Any]) -> dict[str, Any]:
        await self._remove(self.entry(str(params.get("session_id") or "")))
        return {}

    async def _remove(self, entry: SessionEntry) -> None:
        """Forget a session here and everywhere: nothing of it is kept."""
        session_id = entry.session.session_id
        await self._cancel_drain(entry)
        await self.shared.forget(entry)
        if entry.runner is not None:
            await entry.runner.close()
        await entry.channel.close()
        self.entries.pop(session_id, None)
        self.registry.delete_session(session_id)
        for item in entry.queue:
            await forget(item)
        await asyncio.to_thread(attachments.cleanup, session_id)
        await self.publish({"type": "session.removed", "session_id": session_id})

    async def takeover(self, params: dict[str, Any]) -> dict[str, Any]:
        from ..agents.claude.holders import release_holder

        entry = self.entry(str(params.get("session_id") or ""))
        # A close, a message or a bridge that crosses it waits until it is over, or is over first.
        async with entry.lock:
            if self._is_shared(entry):
                raise RcError("conflict", "already attached")
            info = self.agent_info(entry.session.agent)
            if "takeover" not in info.capabilities:
                raise RcError("unsupported", f"{entry.session.agent} sessions cannot be taken over")
            if entry.session.control != "terminal":
                raise RcError("conflict", "this session is not controlled by a terminal")
            if entry.session.state == "running":
                raise RcError("conflict", "the terminal session is busy; try again when it is idle")
            if entry.holder_pid is None or entry.holder_identity is None:
                raise RcError(
                    "conflict", "cannot identify the terminal process holding this session"
                )
            released = await release_holder(entry.holder_pid, entry.holder_identity)
            if not released:
                raise RcError("conflict", "the terminal process did not release the session")
            entry.holder_pid = None
            entry.holder_identity = None
            entry.session.control = "none"
            try:
                await entry.channel.notice("info", "took over from the terminal")
                await self._resume(entry)
            except BaseException:
                # The apps were last told that a terminal has it, and that one is gone.
                entry.session.control = "terminal"
                await self.terminal_holds(entry, False)
                raise
        return {"session": entry.session.to_dict()}

    # ------------------------------------------------------------ attachment

    async def attach_registered(self, attachment: Attachment) -> None:
        """A channel bridge claimed a terminal session (A10: `terminal → shared`).

        One in a background session nobody has said anything in is kept aside, and the session is
        not announced: it has no conversation, and no terminal anybody sits at (A72).
        """
        arrived = self.monotonic()
        start, background = await self._bound_start(attachment)
        session_id = start.session_id if start is not None else attachment.session_id
        if background and self.never_used(session_id):
            attachment.session_id = session_id
            self.quiet.keep(attachment)
            return
        await self._attach(attachment, start, arrived)

    async def attach_in_session(self, attachment: Attachment) -> None:
        """Put a bridge that was kept aside in its session, as its registering would have (A72)."""
        arrived = self.monotonic()
        start, _ = await self._bound_start(attachment)
        await self._attach(attachment, start, arrived)

    async def _attach(
        self, attachment: Attachment, start: SessionStart | None, arrived: float
    ) -> None:
        # What the hook map said when the bridge was placed: nothing awaited since.
        heard = self.bindings.get(attachment.pid)
        entry = await self._attach_entry(attachment, start)
        if entry is None:
            attachment.detach()
            return
        left = self._attached_to(attachment.pid) if attachment.pid > 0 else None
        if left is not None and left is not entry:
            await self._left_meanwhile(left)
        async with entry.lock:
            if entry.runner is not None or entry.closed_at > arrived:
                # A Take over or a close (A61) was what it waited for here, and the CLI it came
                # from went with that. If it is there after all, it dials again at once.
                log.info("let go of a bridge whose session was taken over or closed meanwhile")
                attachment.detach()
                return
            await self.shared.registered(entry, attachment)
        await self._follow_hook(attachment, heard)

    async def _follow_hook(self, attachment: Attachment, heard: Binding | None) -> None:
        """Move a bridge that a hook, heard while it registered, has put in another session.

        A hook cannot move a bridge that is not attached yet, and one that arrives between the
        moment the bridge is placed and the moment it is attached would be lost.
        """
        current = self.bindings.get(attachment.pid)
        if current is None or current is heard:
            return
        if current.start.session_id == attachment.session_id:
            return
        entry = self._attached_to(attachment.pid)
        if entry is not None:
            await self._move_attachment(entry, current.start)

    async def _attach_entry(
        self, attachment: Attachment, start: SessionStart | None
    ) -> SessionEntry | None:
        """The session this bridge speaks for, which is not always the one it names.

        Claude Code hands an MCP server the environment it was spawned with, so
        a bridge reports the id the CLI chose at startup for as long as it runs.
        Where its CLI's hook has said otherwise, now or before the daemon
        restarted, the hook is the fresher account and the attachment follows
        it; so does Claude Code's own record of the CLI where the hook said
        nothing. `start` is that account, None when there is neither.
        """
        if start is not None and start.session_id != attachment.session_id:
            log.info("a bridge was put in the session its CLI is in", source=start.source)
            attachment.session_id = start.session_id
            await self._make_way(start.session_id)
            return self._terminal_entry(start.session_id, attachment.cwd, start.transcript_path)
        await self._make_way(attachment.session_id)
        return self._terminal_entry(attachment.session_id, attachment.cwd, "")

    async def _bound_start(self, attachment: Attachment) -> tuple[SessionStart | None, bool]:
        """Where the CLI behind this bridge is: its hook's last word or Claude Code's record.

        Both are checked against the process, because a pid that a later process was given is not
        the CLI that had it. A process whose start time cannot be read cannot be told from its
        predecessor, so the hook's word stands and the record's is not believed, unless it names
        the background job that the bridge's environment names. Where the two disagree the later
        one wins: the CLI may have moved since the hook spoke, with the daemon down to miss the
        next one, or the record may be the older account. The record alone says whether Claude Code
        runs the session in the background, which is the second answer (A72).
        """
        pid = attachment.pid
        if pid <= 0:
            return None, False
        process = attachment.started = await self.process_start(pid)
        records = await asyncio.to_thread(live.read_records)
        # After everything awaited, so a hook heard while the file was being read is not missed.
        binding = self.bindings.get(pid)
        if binding is not None and process is not None and not binding.is_process(pid, process):
            self.bindings.forget(pid)
            binding = None
        record = live.verified(records, pid, process, attachment.job_id)
        background = record is not None and record.background
        if record is not None and (
            binding is None
            or (record.session_id != binding.start.session_id and record.updated_at > binding.at)
        ):
            named = SessionStart(
                session_id=record.session_id,
                cwd=attachment.cwd,
                pid=pid,
                source="startup",
                transcript_path="",
            )
            return named, background
        return (binding.start if binding is not None else None), background

    def _terminal_entry(self, session_id: str, cwd: str, transcript: str) -> SessionEntry | None:
        """The entry a terminal CLI attaches to, created the first time it is seen."""
        entry = self.entries.get(session_id)
        if entry is not None:
            if entry.runner is not None:
                # This device already drives the session; a second writer would
                # interleave two conversations in one transcript.
                log.warning("refusing a channel attachment for a session we drive")
                return None
            entry.transcript = entry.transcript or transcript or None
            return entry
        session = Session(
            session_id=session_id,
            device_id=self.device_id,
            agent="claude",
            cwd=cwd,
            title="",
            state="idle",
            origin="terminal",
            control="shared",
        )
        entry = self.register_mirrored(session, transcript or None)
        return entry

    async def attach_permission_request(
        self, attachment: Attachment, payload: dict[str, Any]
    ) -> None:
        await self.quiet.wake(attachment.session_id)
        entry = self.entries.get(attachment.session_id)
        if entry is None:
            return
        async with entry.lock:
            await self.shared.permission_request(entry, payload)

    async def attach_question(self, question: HookQuestion) -> None:
        """A `PermissionRequest` hook: the CLI is asking its person something (A20)."""
        await self.quiet.wake(question.session_id)
        entry = self.entries.get(question.session_id)
        if entry is None or entry.shared is None:
            # Nothing is attached to this session, so there is nobody to ask;
            # the CLI's own dialog is the whole of it.
            await question.answer(None)
            return
        async with entry.lock:
            await self.shared.question(entry, question)

    async def attach_question_closed(self, question: HookQuestion) -> None:
        entry = self.entries.get(question.session_id)
        if entry is None or entry.shared is None or self._closed:
            # A daemon that stops hangs up on every hook, and the next one is asked again (A86).
            return
        async with entry.lock:
            await self.shared.question_closed(entry, question)

    async def attach_turn(self, hook: TurnHook) -> dict[str, str]:
        """A turn hook of an attached CLI (A51); a session nothing is attached to gets nothing."""
        if hook.prompt_kind != "command":
            # A slash command may only open a dialog; anything else a hook tells of is a turn.
            await self.quiet.wake(hook.session_id)
        entry = self.entries.get(hook.session_id)
        if entry is None or entry.shared is None:
            return {}
        return await self.shared.turn_hook(entry, hook)

    async def attach_closed(self, attachment: Attachment) -> None:
        """The bridge went away: back to the terminal if the CLI is still alive.

        The CLI the bridge registered is watched for its end, which the kernel reports the moment
        it happens; one that is still there after `EXIT_SETTLE` is looked for in the process
        table as before, and one that is, is watched on for `EXIT_WATCH` more. Not while the
        daemon is stopping, before the settle or during it: every bridge goes with it and no CLI
        does, so the session stays as it is for the next one (A86). One kept aside takes nothing
        with it: its session was never announced (A72).
        """
        if self._closed or await self.quiet.closed(attachment):
            return
        entry = self.entries.get(attachment.session_id)
        if entry is None or entry.shared is None:
            return
        gone = await self.cli_ended(attachment.pid, EXIT_SETTLE)
        if entry.ending and not await self._left_by_close(entry, attachment):
            return
        if self.closing:
            return
        held_by_terminal = not gone and await self._holder_control(entry) == "terminal"
        if not held_by_terminal:
            # The CLI is gone, and what its hook said went with it: a later process may be given
            # its pid. A bridge that closes while its CLI lives, as one reconnecting does, leaves
            # the hook's word where it is.
            self.bindings.forget(attachment.pid)
        control = "terminal" if held_by_terminal else self.released_control(entry)
        async with entry.lock:
            await self.shared.closed(entry, attachment, control)
        if held_by_terminal:
            self._watch_exit(entry, attachment.pid)
        elif self._is_ghost(entry):
            await self.withdraw(entry)

    async def _left_by_close(self, entry: SessionEntry, attachment: Attachment) -> bool:
        """Whether the close from an app that is under way leaves the session as it was (A61).

        One that ends the CLI says what became of the session. One that fails has said nothing,
        and the session is still for a bridge that went meanwhile to hand back.
        """
        async with entry.lock:
            return entry.shared is not None and entry.shared.attachment is attachment

    async def cli_ended(self, pid: int, timeout: float) -> bool:
        """Whether the CLI with this pid ends within `timeout`; an unknown one is waited for."""
        if pid <= 0:
            await asyncio.sleep(timeout)
            return False
        return await self.process_ended(pid, timeout)

    def _watch_exit(self, entry: SessionEntry, pid: int) -> None:
        """Let the session go the moment the CLI still holding it ends, within `EXIT_WATCH`."""
        if pid <= 0 or pid in self._exit_watches or self._closed:
            return
        task = asyncio.get_running_loop().create_task(
            self._await_exit(entry, pid), name="cli-exit-watch"
        )
        self._exit_watches[pid] = task
        task.add_done_callback(lambda _: self._exit_watches.pop(pid, None))

    async def _await_exit(self, entry: SessionEntry, pid: int) -> None:
        if not await self.process_ended(pid, EXIT_WATCH):
            return
        session = entry.session
        if self.entries.get(session.session_id) is not entry or self._closed:
            return
        if entry.shared is not None or entry.runner is not None:
            return
        if session.control != "terminal" or entry.holder_pid != pid or entry.ending:
            return
        log.info("a terminal CLI ended after its bridge closed")
        entry.holder_pid = None
        entry.holder_identity = None
        self.bindings.forget(pid)
        await self.terminal_holds(entry, False)
        if self._is_ghost(entry):
            await self.withdraw(entry)

    async def terminal_holds(self, entry: SessionEntry, holds: bool, running: bool = False) -> None:
        """Say what a scan, or a watched process, found about a session the device does not drive.

        A terminal holding it makes it `terminal`, `readonly` while idle (A7); nothing holding it
        hands it back: to the device when it holds the session (A58), which then sends what waited
        in its queue meanwhile (A64), to nobody otherwise. An archived session nothing has revived
        reads back as `stopped` (`load`), and finding no terminal has taught nothing that would
        change that.
        """
        if entry.ending:
            # A close from an app is ending the terminal's CLI (A61); it says what happened.
            return
        control: Control = "terminal" if holds else self.released_control(entry)
        changed = entry.session.control != control
        if changed:
            entry.session.control = control
            await entry.channel.emit("meta", control=control)
        if holds:
            await entry.channel.set_state("running" if running else "readonly")
        else:
            await entry.channel.set_state("stopped" if entry.session.archived else "idle")
        if changed:
            await entry.channel.publish_summary()
            if not holds:
                entry.let_go_at = entry.session.updated_at
        if not holds and control == "remote" and entry.queue:
            # What waited in the queue while the terminal had it goes out now (A64).
            self.schedule_drain(entry)

    # --------------------------------------------------- the session behind it

    async def attach_session_started(self, start: SessionStart) -> None:
        """A `SessionStart` hook: the CLI at `start.pid` is now in `start.session_id`.

        The hook is the only account of a `/resume` or a `/clear` the device
        gets: those change the session a terminal is in without restarting
        anything, so the bridge keeps naming the session the CLI started on.
        """
        heard = self.bindings.stamp()
        if not self.bindings.remember(start, await self.process_start(start.pid), heard):
            # A later hook of this CLI got past the look at the process first.
            return
        self.quiet.follow(start)
        entry = self._attached_to(start.pid)
        if entry is None or entry.session.session_id == start.session_id:
            return
        if not await self._left_meanwhile(entry):
            await self._move_attachment(entry, start)

    def _attached_to(self, pid: int) -> SessionEntry | None:
        """The session whose live bridge belongs to this CLI process."""
        for entry in self.entries.values():
            state = entry.shared
            if state is not None and state.attachment.pid == pid:
                return entry
        return None

    async def _left_meanwhile(self, entry: SessionEntry) -> bool:
        """Let go of a session the last client left whose CLI is in another one now (A86).

        Its bridge has not dialled this client yet, or dials it for the other session. What the CLI
        wrote last in this one is read first, because that says how its turn ended. False for a
        session that this client is attached to itself.
        """
        state = entry.shared
        if state is None or not state.away:
            return False
        await self.shared.ended_unheard(entry)
        async with entry.lock:
            if state.away and not self._closed:
                await self.shared.closed(entry, state.attachment, self.released_control(entry))
        if self._is_ghost(entry):
            await self.withdraw(entry)
        return True

    async def _move_attachment(self, entry: SessionEntry, start: SessionStart) -> None:
        """Carry a live attachment over to the session its terminal has moved to."""
        state = entry.shared
        if state is None:
            return
        attachment = state.attachment
        await self._make_way(start.session_id)
        target = self._terminal_entry(start.session_id, start.cwd, start.transcript_path)
        if target is None:
            return
        log.info("a terminal moved to another session", source=start.source)
        attachment.session_id = start.session_id
        async with entry.lock:
            entry.holder_pid = None
            entry.holder_identity = None
            await self.shared.closed(entry, attachment, self.released_control(entry))
        async with target.lock:
            await self.shared.registered(target, attachment)
        if not attachment.alive:
            # Its connection ended while it was between the two, where that closed nothing.
            await self.attach_closed(attachment)
        if self._is_ghost(entry):
            await self.withdraw(entry)

    # ------------------------------------------------- ghosts and withdrawals

    def _is_ghost(self, entry: SessionEntry) -> bool:
        """A session a terminal announced and left without ever using it.

        Every interactive `claude` names a session before anyone types into it,
        and picking another one with `/resume` leaves that name behind: no
        transcript is ever written for it and nothing is ever said in it. The
        test for "nothing was said" is the stored history rather than
        `last_seq`, which counts the `meta` and `status` events an attachment
        publishes about itself and is never 0 for a session that was attached.
        """
        return entry.shared is None and self._unspoken(entry)

    def never_used(self, session_id: str) -> bool:
        """Whether a session a terminal CLI is in has no conversation, known here or not (A72)."""
        entry = self.entries.get(session_id)
        if entry is not None:
            return self._unspoken(entry)
        return transcripts.find_transcript(session_id) is None

    def _unspoken(self, entry: SessionEntry) -> bool:
        """Whether nothing was ever said in this session, which a terminal announced."""
        session = entry.session
        if session.agent != "claude" or session.origin != "terminal":
            return False
        if entry.runner is not None or entry.transcript is not None:
            return False
        if self.registry.has_events(session.session_id):
            return False
        return transcripts.find_transcript(session.session_id) is None

    async def sweep_ghosts(self) -> None:
        """Drop every ghost the device is holding, and repeat older removals.

        Run from the mirror's scan, which also runs once the gateway link comes
        up: a `session.removed` published while the link was down was dropped,
        and the gateway keeps every session a device has ever announced, so an
        unrepeated removal would leave the ghost in the apps. A background
        session that has been used since is no ghost, so those are attached first (A72).
        """
        await self._repeat_removals()
        await self.quiet.sweep()
        for entry in list(self.entries.values()):
            if self._is_ghost(entry):
                await self.withdraw(entry)

    async def hang_up_abandoned(self, scan: HolderScan) -> None:
        """End the device's own pseudo-terminals whose person's terminal is gone (A72).

        A proxy goes with its window by itself. One from before it did, or one that is stuck, would
        stay for ever, and hold a CLI on a terminal nobody can reach. Every scan has to have found
        it so for `ABANDONED_FOR`: one whose window has only just closed is seeing its CLI out.
        A CLI that has lost its proxy already is continued, so that it leaves as well.
        """
        if not scan.complete:
            return
        now = self.monotonic()
        since = {
            proxy.identity: self._abandoned.get(proxy.identity, now) for proxy in scan.abandoned
        }
        # Before anything is waited for: a scan cut off here leaves the next one all it knew.
        self._abandoned = since
        for proxy in scan.abandoned:
            if now - since[proxy.identity] >= ABANDONED_FOR and await hang_up(proxy):
                log.info("ended a terminal proxy whose window is gone", pid=proxy.pid)
        await self._wake_orphaned(scan)

    async def _wake_orphaned(self, scan: HolderScan) -> None:
        """Continue every CLI whose proxy is gone, once: a stopped one could never leave (A72).

        `kill -9` on a job stopped with Ctrl-Z ends the proxy alone. On macOS the CLI then stayed
        stopped for ever, and its session in the list with it.
        """
        self._woken &= {cli.identity for cli in scan.orphaned}
        for cli in scan.orphaned:
            if cli.identity not in self._woken and await wake(cli):
                self._woken.add(cli.identity)
                log.info("continued a CLI whose terminal proxy is gone", pid=cli.pid)

    async def withdraw(self, entry: SessionEntry) -> None:
        """Remove a session nobody asked about, and keep saying so until a link carries it.

        The gateway keeps every session a device has ever announced, so a
        `session.removed` the device sends of its own accord — a ghost (A16), a
        thread another application owns (A18) — has to survive a link that was
        down when it went out. It is on record before it goes out, as one no
        link has carried: the scan this runs in can be cut off in between, and
        the session would be gone here and stay in the apps for good.
        """
        session_id = entry.session.session_id
        # With no room the frame `_remove` publishes is dropped, so the removal is said again on
        # the next pass rather than on the next link.
        link = self._link if self.link_up() and self.link_room() > 0 else UNSAID
        record = (UNSAID, session_id)
        self._removed.append(record)
        lost = len(self._removed) - MAX_PENDING_REMOVALS
        if lost > 0:
            del self._removed[:lost]
            log.warning("removals the gateway may never hear of were forgotten", count=lost)
        await self._remove(entry)
        self._went_out(record, link)

    def _went_out(self, record: tuple[int, str], link: int) -> None:
        """Note which link a removal on record went out on, unless a pass has said it since."""
        for index in reversed(range(len(self._removed))):
            if self._removed[index] == record:
                self._removed[index] = (link, record[1])
                return

    async def _repeat_removals(self) -> None:
        """Announce again every removal that went out over an earlier link.

        Only while the link is up: a repeat published into a gap would be
        dropped like the original, and the record with it. Not for a session
        that is here: it has come back since, or its withdrawal was cut off
        before it went.
        """
        self._settle_removals()
        if not self.link_up():
            return
        current = self._link
        # No more than the link takes now, leaving room for everything else: the rest wait for the
        # next pass, which comes with the next scan.
        room = max(0, self.link_room() - REMOVAL_HEADROOM)
        stale = [
            item
            for item in self._removed
            if item[0] < current and item[1] not in self._unwritten and item[1] not in self.entries
        ][:room]
        said: set[tuple[int, str]] = set()
        for item in stale:
            frame = {"type": "session.removed", "session_id": item[1]}
            if self.offer is None:
                await self.publish(frame)
                said.add(item)
                continue
            receipt = self.offer(frame)
            if receipt is None:
                break
            self._unwritten[item[1]] = receipt
        self._removed = [item for item in self._removed if item not in said]

    def _settle_removals(self) -> None:
        """Forget the repeated removals the link has written; one it dropped is said again."""
        written: set[str] = set()
        for session_id, receipt in list(self._unwritten.items()):
            if receipt.done():
                del self._unwritten[session_id]
                if not receipt.cancelled() and receipt.result():
                    written.add(session_id)
        if written:
            self._removed = [item for item in self._removed if item[1] not in written]

    async def _holder_control(self, entry: SessionEntry) -> str:
        """Whether the CLI whose bridge just closed is still sitting in the terminal.

        The bridge registered the CLI's own pid, so this asks after that exact
        process. The working directory is deliberately not offered: it cannot
        tell this session's CLI from another one started beside it.
        """
        from ..agents.claude.holders import SessionRef, scan_holders

        scan = await scan_holders()
        if not scan.complete:
            log.warning("the terminal holder scan was incomplete; the terminal keeps the session")
            return "terminal"
        session_id = entry.session.session_id
        ref = SessionRef(session_id, pid=entry.holder_pid, identity=entry.holder_identity)
        holder = scan.assign([ref]).get(session_id)
        entry.holder_pid = holder.pid if holder else None
        entry.holder_identity = holder.identity if holder else None
        return "terminal" if holder is not None else "none"
