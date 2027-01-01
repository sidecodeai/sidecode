"""Mirror agent sessions that were started in a terminal on this device.

Discovery re-scans every 10 s; live files are tailed every 2 s, and at once when
something waits on the rows an attached session is writing. An attached Claude
session's transcript is looked for on every tail pass until it is found. A
session the daemon drives itself is never ingested from disk, so events are
never doubled. The shared Codex daemon and the Grok leader are kept current on
loops of their own, every 10 s as well, so a slow answer from either never holds
back what the scan says about the other agents' terminals. The settings of the
sessions known from an earlier run are read beside the scans too, once.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from ..agents.claude import subagents, transcripts
from ..agents.claude.calls import LOOKBACK, read_calls
from ..agents.claude.holders import Holder, HolderScan, SessionRef, scan_holders
from ..agents.codex import rollouts
from ..agents.codex.daemon.service import CodexDaemonService
from ..agents.codex.holding import in_terminals
from ..agents.codex.runtime import resolve_binary as resolve_codex
from ..agents.grok import cursor as grok_cursor
from ..agents.grok import sessions as grok_sessions
from ..agents.grok.runtime import resolve_binary as resolve_grok
from ..agents.grok.service import GrokLeaderService
from ..agents.grok.translate import SETTINGS as GROK_SETTINGS
from ..agents.odd_rows import spared
from ..config import MirrorConfig
from ..logging_setup import logger
from ..models import Control, Session, now_ms
from ..procscan import Proc, file_writers
from ..rounds import ROUND_LIMIT, own_thread, run_round
from . import offsets, titles
from .hub import SessionEntry, SessionHub
from .limits import TurnEnd
from .rosters import ClaudeRosters
from .scan_timing import ScanTimer

log = logger("rc_client.mirror")

SCAN_INTERVAL = 10.0
TAIL_INTERVAL = 2.0
# How long a stop waits for the tail pass under way to say what it has read.
LAST_PASS_WAIT = 3.0
BACKFILL_BYTES = 4 * 1024 * 1024

Tailer = transcripts.TranscriptTailer | rollouts.RolloutTailer | grok_sessions.GrokTailer
# What does a read on a thread: `asyncio.to_thread`, or `own_thread` with the kind of the read.
InThread = Callable[..., Awaitable[Any]]


def _turn_trigger(tailer: Tailer) -> str:
    """What the rows just read say started the turn (amendment A30).

    Only Claude sessions are shared with a terminal, and only their transcripts
    carry a message another agent filed as a user turn.
    """
    if isinstance(tailer, transcripts.TranscriptTailer):
        return tailer.turn_trigger
    return "terminal"


def _turn_end(tailer: Tailer) -> TurnEnd:
    """How the rows just read say the turn ended (amendments A32, A35).

    Only a Claude transcript records the marker the CLI leaves where the person
    interrupted a turn, and the row it makes up where a request to the API
    failed, the usage limit's among them; every other tailer lets its turns run
    out.
    """
    if isinstance(tailer, transcripts.TranscriptTailer):
        return TurnEnd(tailer.stop_reason, tailer.limit, tailer.typed)
    return TurnEnd()


@dataclass(slots=True)
class ClaudeMirror:
    """One mirrored Claude session: its transcript, and the subagents it started.

    `working` is the last answer the watch gave. The last subagent finishing
    writes nothing to the parent's transcript that the mirror can count on, so
    the flag is what turns that into an edge worth publishing. `left` marks one
    the last client read, until the subagents that ended with no client there
    to hear of it have been looked for (A86).
    """

    tailer: transcripts.TranscriptTailer
    working: bool = False
    left: bool = False
    subagents: subagents.SubagentWatch = field(init=False)

    def __post_init__(self) -> None:
        self.subagents = subagents.SubagentWatch.for_transcript(self.tailer.path)

    @property
    def busy(self) -> bool:
        """Working means all of it: this session's own turn, or a subagent's."""
        return self.tailer.awaiting_reply or self.working


@dataclass(slots=True)
class CodexMirror:
    tailer: rollouts.RolloutTailer


@dataclass(slots=True)
class GrokMirror:
    tailer: grok_sessions.GrokTailer


def _seen(entry: SessionEntry) -> tuple[Control, float]:
    """Who holds a session, and when a close last filed it.

    The second because the first can be back where it was: a terminal takes a session that nobody
    held, and a close ends the CLI, all of it during one look.
    """
    return entry.session.control, entry.closed_at


class MirrorService:
    def __init__(
        self,
        hub: SessionHub,
        limits: MirrorConfig | None = None,
        *,
        codex_daemon: CodexDaemonService | None = None,
        grok_leader: GrokLeaderService | None = None,
    ) -> None:
        self.hub = hub
        self.limits = limits or MirrorConfig()
        self.codex_daemon = codex_daemon
        self.grok_leader = grok_leader
        self._claude: dict[str, ClaudeMirror] = {}
        self._codex: dict[str, CodexMirror] = {}
        self._grok: dict[str, GrokMirror] = {}
        self._rosters = ClaudeRosters()
        # Title-only tails for Claude sessions this device drives itself.
        self._titles: dict[str, transcripts.TitleTail] = {}
        # Sessions whose transcript has already been read once for the settings
        # in force (A17); the backfill costs a whole file and is worth doing once.
        self._settings_read: set[str] = set()
        # Set when something waits on rows an attached session is writing (A40),
        # and the sessions whose turn state is reported then even with no rows:
        # a turn's `Stop` may come after its last row was read (A51).
        self._wake = asyncio.Event()
        self._settling: set[str] = set()
        # Who waits until a transcript has been read to its end, by its session (A86).
        self._reading_out: dict[str, asyncio.Event] = {}
        self._tasks: list[asyncio.Task[None]] = []
        # The one of them that reads, which a stop lets come to the end of its pass.
        self._tail: asyncio.Task[None] | None = None
        self._stopping = False
        # Set once the first scan has said who holds each session, whether it worked or not.
        self._settled = asyncio.Event()
        self._started = False

    def start(self) -> None:
        self.hub.shared.reader = self
        self._started = True
        self._read_on()
        # Named, because a round that is given up is logged under its loop's name.
        self._tail = asyncio.create_task(self._tail_loop(), name="terminal-tail")
        self._tasks = [
            asyncio.create_task(self._scan_loop(), name="terminal-scan"),
            asyncio.create_task(self._settings_loop(), name="settings-backfill"),
            self._tail,
        ]
        codex_daemon, grok_leader = self.codex_daemon, self.grok_leader
        if codex_daemon is not None:
            ticks = self._tick_loop("codex", codex_daemon.tick, resolve_codex)
            self._tasks.append(asyncio.create_task(ticks, name="codex-tick"))
        if grok_leader is not None:
            ticks = self._tick_loop("grok", grok_leader.tick, resolve_grok)
            self._tasks.append(asyncio.create_task(ticks, name="grok-tick"))

    async def stop(self) -> None:
        """Stop looking and reading, and leave the next client the readers as they stand (A86).

        A pass moves its readers on before it has said what they read, so it comes to its end
        first. Of one that does not, no reader is left: the next client reads on from the marks.
        """
        if self.hub.shared.reader is self:
            self.hub.shared.reader = None
        self._stopping = True
        self._wake.set()
        for task in self._tasks:
            if task is not self._tail:
                task.cancel()
        if self._tail is not None:
            ended, _ = await asyncio.wait({self._tail}, timeout=LAST_PASS_WAIT)
            if ended:
                self._leave_readers()
            self._tail.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks, self._tail = [], None

    def _leave_readers(self) -> None:
        self.hub.carry_over.readers = {
            session_id: mirror.tailer
            for session_id, mirror in self._claude.items()
            if (entry := self.hub.entries.get(session_id)) is not None and entry.shared is not None
        }

    def _read_on(self) -> None:
        """Read on in the sessions the last client was attached to, with the readers it left (A86).

        At once: what their CLIs have done since decides what may go to them. Where the last client
        left no reader, one that begins at the mark is told of the turn under way, which no row
        after the mark speaks of.
        """
        readers, self.hub.carry_over.readers = self.hub.carry_over.readers, {}
        for session_id, entry in self.hub.entries.items():
            state = entry.shared
            if state is None or not self._adoptable(entry):
                continue
            tailer = readers.get(session_id)
            if tailer is None and entry.transcript is not None:
                tailer = transcripts.TranscriptTailer(entry.transcript, entry.session.cwd)
                tailer.offset = self._initial_offset(session_id, tailer.path)
                tailer.awaiting_reply, tailer.turn_trigger = state.running, state.trigger
            if tailer is not None:
                entry.transcript = tailer.path
                mirror = ClaudeMirror(tailer=tailer, working=state.subagents, left=True)
                self._claude[session_id] = mirror
                self.settle_soon(session_id, 0.0)

    async def wait_settled(self, timeout: float) -> bool:
        """Wait up to `timeout` for the first scan to say who holds each session; whether it has.

        The hub restores every session as held by nothing, and a hello that said so would tell
        the gateway that each terminal still running had exited: it shows no mark for a session
        nothing holds. A mirror that was never started has no scan to wait for.
        """
        if not self._started or self._settled.is_set():
            return True
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._settled.wait(), timeout)
        return self._settled.is_set()

    def read_soon(self) -> None:
        """Make the next tail pass now rather than at the end of the interval."""
        self._wake.set()

    def settle_soon(self, session_id: str, delay: float) -> None:
        """Report a session's turn state after `delay`, whether or not rows came."""

        def due() -> None:
            self._settling.add(session_id)
            self._wake.set()

        asyncio.get_running_loop().call_later(delay, due)

    async def read_out(self, session_id: str) -> None:
        """Wait until a session's transcript is read to its end, and what it says is reported.

        For a CLI that writes no more there, or this could take for ever.
        """
        waiting = self._reading_out.setdefault(session_id, asyncio.Event())
        self._settling.add(session_id)
        self._wake.set()
        try:
            await waiting.wait()
        finally:
            self._reading_out.pop(session_id, None)

    # ---------------------------------------------------------------- scans

    async def _scan_loop(self) -> None:
        # Who holds what comes first: it is what a hello says about every session,
        # and the settings take a whole file per session.
        try:
            await self._scan_round(settings=False)
        finally:
            self._settled.set()
        while True:
            await self._scan_round()
            await asyncio.sleep(SCAN_INTERVAL)

    async def _settings_loop(self) -> None:
        """Read the settings of the sessions the hub starts with, until one pass is through them.

        A pass that is given up has read some of them, and the next one goes on with the rest. It
        runs beside the scans, which would otherwise wait with it for a transcript that cannot be
        read.
        """
        await self._settled.wait()
        while not await run_round(
            self._backfill_known,
            log,
            "terminal session settings backfill failed",
            limit=ROUND_LIMIT,
        ):
            await asyncio.sleep(SCAN_INTERVAL)

    async def _scan_round(self, *, settings: bool = True) -> None:
        timer = ScanTimer()
        await run_round(
            lambda: self.scan_once(settings=settings, timer=timer),
            log,
            "terminal session scan failed",
            limit=ROUND_LIMIT,
            part=lambda: timer.part,
        )

    async def _tick_loop(
        self,
        agent: str,
        tick: Callable[[str | None], Awaitable[None]],
        binary: Callable[[], str | None],
    ) -> None:
        """Keep one agent's own service current, apart from the scan.

        The Codex daemon and the Grok leader answer when they can, and the scan
        that says who holds every other session used to wait for them; a tick
        that fails, or is given up, is said once and tried again at the next
        interval.
        """
        while True:
            await run_round(
                lambda: tick(binary()),
                log,
                "agent service tick failed",
                limit=ROUND_LIMIT,
                agent=agent,
            )
            await asyncio.sleep(SCAN_INTERVAL)

    async def scan_once(self, *, settings: bool = True, timer: ScanTimer | None = None) -> None:
        """Re-scan the agent state directories and refresh who controls what.

        Only the filesystem walk runs off the loop: registering a mirror
        creates tasks, so it must happen on the event loop thread. `settings`
        is whether the sessions just adopted have their settings read too. The
        scan says how long each part of it took, on `timer` when the caller
        wants to know how far it is.
        """
        timer = timer or ScanTimer()
        found_claude = await own_thread(
            "claude-files",
            transcripts.discover,
            self.limits.max_sessions,
            self.limits.max_age_days,
        )
        timer.lap("claude_discover")
        # Claude's terminals first: the first hello waits for who holds what.
        self._adopt_claude(found_claude)
        # After the adoption, so a session whose transcript was just found is
        # never mistaken for one that never had one.
        await self.hub.sweep_ghosts()
        timer.lap("claude_adopt")
        await self._refresh_claude_control()
        timer.lap("claude_control")
        found_codex = await self._discover_codex()
        timer.lap("codex_discover")
        found_grok = await self._discover_grok()
        timer.lap("grok_discover")
        if found_codex is not None:
            self._adopt_codex(found_codex)
        if found_grok is not None:
            await self._adopt_grok(found_grok)
        timer.lap("adopt")
        await self._watch_titles()
        timer.lap("titles")
        if found_codex is not None:
            await self._refresh_codex_control()
        timer.lap("codex_control")
        if found_grok is not None:
            await self._refresh_grok_control()
        timer.lap("grok_control")
        if settings:
            # Every mirrored session whose settings have not been read yet: the
            # ones just adopted, and any whose read failed last time.
            await self._backfill_settings(
                list(self._claude), partial(own_thread, "adopted-settings")
            )
            timer.lap("settings")
        timer.report(claude=len(self._claude), codex=len(self._codex), grok=len(self._grok))

    async def _discover_codex(self) -> list[rollouts.RolloutInfo] | None:
        """The rollouts to mirror, or None until the shared daemon has been tried and read.

        The device tries the daemon in the background as it starts (A11): a
        thread the daemon serves is the daemon's to describe, and until its
        index has been read once the mirror would take such a thread for a
        terminal's own, held by the daemon's process.
        """
        if self.codex_daemon is not None and not self.codex_daemon.indexed:
            return None
        return await own_thread(
            "codex-files", rollouts.discover, self.limits.max_sessions, self.limits.max_age_days
        )

    async def _discover_grok(self) -> list[grok_sessions.GrokSessionInfo] | None:
        """The update logs to mirror, or None while the leader has not been tried yet (A28)."""
        if self.grok_leader is not None and not self.grok_leader.attempted:
            return None
        return await own_thread(
            "grok-files", grok_sessions.discover, self.limits.max_sessions, self.limits.max_age_days
        )

    def _driven_claude(self) -> set[str]:
        """Claude sessions this device is running right now.

        Their events come from the SDK, so the mirror never adopts them; the
        title the CLI writes for itself reaches nobody unless it is read here.
        """
        return {
            session_id
            for session_id, entry in self.hub.entries.items()
            if entry.session.agent == "claude"
            and entry.session.origin == "remote"
            and entry.runner is not None
        }

    async def _watch_titles(self) -> None:
        """Keep one title-only tail per session this device drives."""
        wanted = self._driven_claude()
        for session_id in list(self._titles):
            if session_id not in wanted:
                self._titles.pop(session_id, None)
        for session_id in sorted(wanted - set(self._titles)):
            path = await asyncio.to_thread(transcripts.find_transcript, session_id)
            if path is not None:
                self._titles[session_id] = transcripts.TitleTail(path=str(path))

    async def _read_titles(self) -> None:
        """Publish any title the CLI has written since the last read."""
        for session_id, tail in list(self._titles.items()):
            entry = self.hub.entries.get(session_id)
            if entry is None:
                self._titles.pop(session_id, None)
                continue
            for title in await asyncio.to_thread(tail.read_new):
                await self._apply_title(entry, title)

    async def _apply_title(self, entry: SessionEntry, title: transcripts.Title) -> None:
        """A `/rename` in the terminal is as sticky as one set from an app.

        It is also what confirms a rename the device typed there (A55).
        """
        if title.by_user:
            await titles.from_user(entry.channel, title.text)
            await self.hub.shared.title_seen(entry, title.text)
        else:
            await titles.from_agent(entry.channel, title.text)

    def _offset_key(self, session_id: str) -> str:
        return offsets.offset_key(session_id)

    def _initial_offset(self, session_id: str, path: str) -> int:
        stored = self.hub.registry.get_kv(self._offset_key(session_id))
        if stored is not None and stored.isdigit():
            return int(stored)
        try:
            size = os.path.getsize(path)
        except OSError:
            return 0
        return max(0, size - BACKFILL_BYTES)

    def _adopt_claude(self, found: list[transcripts.TranscriptInfo]) -> list[str]:
        adopted: list[str] = []
        for info in found:
            if info.session_id in self._claude:
                continue
            entry = self.hub.entries.get(info.session_id)
            if entry is not None and not self._adoptable(entry):
                continue
            if entry is None:
                entry = self.hub.register_mirrored(
                    Session(
                        session_id=info.session_id,
                        device_id=self.hub.device_id,
                        agent="claude",
                        cwd=info.cwd,
                        title="",
                        state="idle",
                        origin="terminal",
                        control="none",
                        created_at=int(info.mtime * 1000),
                        updated_at=int(info.mtime * 1000),
                    ),
                    transcript=info.path,
                )
            tailer = transcripts.TranscriptTailer(path=info.path, cwd=info.cwd)
            tailer.offset = self._initial_offset(info.session_id, info.path)
            entry.transcript = info.path
            self._claude[info.session_id] = ClaudeMirror(tailer=tailer)
            adopted.append(info.session_id)
        return adopted

    async def _adopt_attached(self) -> None:
        """Read an attached session from its first row, not from the next scan.

        A terminal attaches before it has written anything, and its transcript
        appears with the first row: a message, or a command the device typed
        and is waiting to see confirmed (A40). The scan finds a new file up to
        ten seconds later, longer than that wait, so every tail pass looks for
        the transcripts attached sessions still lack.
        """
        found: list[transcripts.TranscriptInfo] = []
        for session_id, entry in list(self.hub.entries.items()):
            if entry.shared is None or entry.session.agent != "claude":
                continue
            if session_id in self._claude or not self._adoptable(entry):
                continue
            info = await asyncio.to_thread(transcripts.find_info, session_id)
            if info is not None:
                found.append(info)
        if found:
            await self._backfill_settings(self._adopt_claude(found))

    # ------------------------------------------------------------- settings

    async def _backfill_known(self) -> bool:
        """Read the settings of every mirrored Claude session the hub starts with; True at the end.

        A session restored from the registry has no mirror yet, and one whose
        transcript is too old to be re-discovered never gets one, so this pass is
        the only place their model, permission mode and effort are read.
        """
        await self._backfill_settings(
            [
                session_id
                for session_id, entry in self.hub.entries.items()
                if entry.session.agent == "claude" and self._adoptable(entry)
            ],
            partial(own_thread, "known-settings"),
        )
        return True

    async def _backfill_settings(
        self, session_ids: list[str], in_thread: InThread = asyncio.to_thread
    ) -> None:
        """Publish what the terminal chose, from one whole-file read per session.

        Only a read that worked counts as done: one that failed is tried again
        at the next scan, and never keeps the other sessions from theirs.
        """
        for session_id in session_ids:
            entry = self.hub.entries.get(session_id)
            if entry is None or session_id in self._settings_read:
                continue
            if not self._adoptable(entry):
                continue
            # Before the read, so that two passes beside each other never read one file twice.
            self._settings_read.add(session_id)
            settings: dict[str, str] | None = None
            try:
                path = await self._transcript_path(entry, session_id, in_thread)
                if path is not None:
                    settings = await in_thread(transcripts.latest_settings, path)
            except Exception as exc:
                log.warning("reading a session's settings failed", error=type(exc).__name__)
            finally:
                if settings is None:
                    # Nothing of it was read, given up in the middle or not: a later pass does.
                    self._settings_read.discard(session_id)
            if settings:
                # An effort set for the next turn stands over the one the rows still name (A79).
                await entry.channel.set_meta(**self.hub.shared.settings_seen(entry, settings))

    @staticmethod
    async def _transcript_path(
        entry: SessionEntry, session_id: str, in_thread: InThread = asyncio.to_thread
    ) -> str | None:
        if entry.transcript is not None:
            return entry.transcript
        found = await in_thread(transcripts.find_transcript, session_id)
        return str(found) if found is not None else None

    def _codex_is_daemons(self, thread_id: str) -> bool:
        """A thread the shared daemon knows is read from the daemon, never from disk.

        What is left for the rollout mirror is exactly A11's fourth row: a TUI
        started with configuration overrides, which runs its own embedded
        app-server and is invisible to the daemon.
        """
        return self.codex_daemon is not None and self.codex_daemon.knows(thread_id)

    def _grok_is_leaders(self, session_id: str) -> bool:
        """A session the leader holds is read from the leader, never from disk.

        What is left for the update-log mirror is A28's third row: a `grok`
        started with `use_leader` off or under a sandbox profile, which runs its
        own agent and is invisible to the leader.
        """
        return self.grok_leader is not None and self.grok_leader.knows(session_id)

    def _drop_departed(self, mirrors: dict[str, Any], window: set[str]) -> None:
        """Stop reading every file that left the discovery window and that no terminal holds.

        A file the scan no longer lists is older than the window, or one of more
        than it keeps, and reading it every two seconds and asking who writes it
        every ten cost more with every day the daemon ran. A terminal that takes
        the session up again writes the file, which brings it back into the
        window and has it adopted again.
        """
        for session_id in list(mirrors):
            if session_id in window:
                continue
            entry = self.hub.entries.get(session_id)
            if entry is None or entry.session.control != "terminal":
                mirrors.pop(session_id, None)

    def _adopt_codex(self, found: list[rollouts.RolloutInfo]) -> None:
        self._drop_departed(self._codex, {info.thread_id for info in found})
        for info in found:
            if info.thread_id in self._codex or self._codex_is_daemons(info.thread_id):
                continue
            entry = self.hub.entries.get(info.thread_id)
            if entry is not None and not self._adoptable(entry):
                continue
            if entry is None:
                entry = self.hub.register_mirrored(
                    Session(
                        session_id=info.thread_id,
                        device_id=self.hub.device_id,
                        agent="codex",
                        cwd=info.cwd,
                        title="",
                        state="idle",
                        origin="terminal",
                        control="none",
                        created_at=int(info.mtime * 1000),
                        updated_at=int(info.mtime * 1000),
                    ),
                    transcript=info.path,
                )
            entry.transcript = info.path
            self._follow_codex(info.thread_id, info.path, info.cwd)
        for entry, path in self._held_beyond("codex", self._codex):
            if self._reads_on(entry.session.session_id):
                self._follow_codex(entry.session.session_id, path, entry.session.cwd)

    def _reads_on(self, thread_id: str) -> bool:
        """Whether what the device has of a thread was read from its rollout, up to a mark.

        One without a mark has its history from the daemon, which gives what comes after it as
        well once the thread is resumed. Read from the rollout, all of it would come twice.
        """
        marked = self.hub.registry.get_kv(self._offset_key(thread_id)) is not None
        return marked and not self._codex_is_daemons(thread_id)

    def _follow_codex(self, thread_id: str, path: str, cwd: str) -> None:
        tailer = rollouts.RolloutTailer(path=path, cwd=cwd)
        tailer.offset = self._initial_offset(thread_id, path)
        self._codex[thread_id] = CodexMirror(tailer=tailer)

    def _held_beyond(
        self, agent: str, mirrors: Mapping[str, Any]
    ) -> Iterator[tuple[SessionEntry, str]]:
        """The sessions a terminal has open whose files are too old for the scan (A81).

        The hub finds the terminal when one of them is opened, or before it would resume one. It is
        followed from then on like the others a terminal holds, so that its rows are read and
        somebody notices when the terminal lets go.
        """
        for session_id, entry in list(self.hub.entries.items()):
            session, path = entry.session, entry.transcript
            if session.agent != agent or session.control != "terminal" or path is None:
                continue
            if session_id not in mirrors and self._adoptable(entry):
                yield entry, path

    async def _adopt_grok(self, found: list[grok_sessions.GrokSessionInfo]) -> None:
        """Take on a Grok session from the update log it keeps for itself.

        Grok names its own sessions, so the title and the settings in force are
        read straight out of `summary.json` rather than waited for.
        """
        self._drop_departed(self._grok, {info.session_id for info in found})
        for info in found:
            if info.session_id in self._grok or self._grok_is_leaders(info.session_id):
                continue
            entry = self.hub.entries.get(info.session_id)
            if entry is not None and not self._adoptable(entry):
                continue
            if entry is None:
                entry = self.hub.register_mirrored(
                    Session(
                        session_id=info.session_id,
                        device_id=self.hub.device_id,
                        agent="grok",
                        cwd=info.cwd,
                        title="",
                        state="idle",
                        origin="terminal",
                        control="none",
                        created_at=int(info.mtime * 1000),
                        updated_at=int(info.mtime * 1000),
                    ),
                    transcript=info.path,
                )
            entry.transcript = info.path
            self._follow_grok(info.session_id, info.path, info.cwd)
            if info.settings:
                await entry.channel.set_meta(**info.settings)
            if info.title:
                # A title Grok marks as a manual `/rename` is the user's (A55).
                named = titles.from_user if info.title_is_manual else titles.from_agent
                await named(entry.channel, info.title)
        for entry, path in self._held_beyond("grok", self._grok):
            if not self._grok_is_leaders(entry.session.session_id):
                self._follow_grok(entry.session.session_id, path, entry.session.cwd)

    def _follow_grok(self, session_id: str, path: str, cwd: str) -> None:
        tailer = grok_sessions.GrokTailer(path=path, cwd=cwd)
        tailer.offset = self._initial_offset(session_id, path)
        tailer.resume_from = grok_cursor.read(self.hub.registry, session_id)
        self._grok[session_id] = GrokMirror(tailer=tailer)

    async def _refresh_grok_control(self) -> None:
        """Grok's own registry says who is live; the file's writers are the fallback.

        The writers of every file the registry does not answer for are read in
        one pass, not one helper process per file.
        """
        tracked: list[tuple[str, SessionEntry, GrokMirror]] = []
        for session_id, mirror in list(self._grok.items()):
            if self._grok_is_leaders(session_id):
                self._grok.pop(session_id, None)
                continue
            entry = self._live_entry(session_id, self._grok)
            if entry is not None:
                tracked.append((session_id, entry, mirror))
        seen = {session_id: _seen(entry) for session_id, entry, _ in tracked}
        active, _ = await asyncio.to_thread(grok_sessions.active_ids)
        unanswered = [item for item in tracked if item[0] not in active]
        writers = await file_writers(grok_sessions.WRITERS) if unanswered else None
        if writers is not None and not writers.complete:
            log.warning("the grok log writers could not be read; control is left as it was")
        for session_id, entry, mirror in tracked:
            if not self._as_looked_at(session_id, entry, seen[session_id]):
                continue
            if session_id in active:
                owned = True
            elif writers is None or not writers.complete:
                continue
            else:
                owned = bool(writers.of(mirror.tailer.path))
            await self.hub.terminal_holds(entry, owned, mirror.tailer.running)

    @staticmethod
    def _adoptable(entry: SessionEntry) -> bool:
        """Whether the transcript on disk is someone else's to read.

        A session we drive writes its own transcript, so re-reading it would
        replay the whole conversation as terminal messages with fresh block ids.
        `origin` is persisted, which is what makes this survive a restart, when
        the runner is gone but the session is still ours.
        """
        return entry.runner is None and entry.session.origin != "remote"

    def _as_looked_at(
        self, session_id: str, entry: SessionEntry, seen: tuple[Control, float]
    ) -> bool:
        """Whether what a look at the processes found still holds for a session.

        A look takes a moment, and what changes a session meanwhile knows better: a close or a
        take over has ended the CLI the look had already seen, and applying it would bring the
        closed row back (A61), or give the terminal a session the device drives. `seen` is what
        `_seen` said as the look began. The next scan looks again.
        """
        return (
            self.hub.entries.get(session_id) is entry
            and entry.runner is None
            and _seen(entry) == seen
        )

    def _live_entry(self, session_id: str, mirrors: dict[str, Any]) -> SessionEntry | None:
        """Re-resolve the hub entry, dropping the mirror when it is no longer ours.

        The hub replaces the entry object on rekey and removes it on delete, so
        holding the object would keep a deleted session alive and would fight a
        live runner for the same id.
        """
        entry = self.hub.entries.get(session_id)
        if entry is None or not self._adoptable(entry):
            mirrors.pop(session_id, None)
            return None
        return entry

    def _claude_tracked(self) -> list[tuple[str, SessionEntry, ClaudeMirror | None]]:
        """Every Claude session whose owner has to be re-checked this round.

        Sessions with a transcript come from the mirror; a session an attachment
        created before its first turn has no transcript yet, and would otherwise
        never learn that its CLI has gone. One an app launched is never mirrored,
        and while no process of the device's runs it, nothing else would tell of
        a CLI the shim did not start in it.
        """
        tracked: list[tuple[str, SessionEntry, ClaudeMirror | None]] = []
        for session_id, mirror in list(self._claude.items()):
            entry = self._live_entry(session_id, self._claude)
            if entry is not None:
                tracked.append((session_id, entry, mirror))
        seen = {session_id for session_id, _, _ in tracked}
        for session_id, entry in list(self.hub.entries.items()):
            if session_id in seen or entry.session.agent != "claude":
                continue
            known = entry.shared is not None or entry.session.control == "terminal"
            if entry.runner is None and (known or entry.session.origin == "remote"):
                tracked.append((session_id, entry, None))
        return tracked

    async def _refresh_claude_control(self) -> None:
        """Pair every tracked session with the terminal process running it, if any.

        The whole round is assigned at once so one process cannot be handed to
        several sessions: an attached session claims its own CLI by the pid the
        bridge registered, which is what keeps the other sessions in the same
        directory out of it.
        """
        tracked = self._claude_tracked()
        driven = self._own_claude_processes()
        if not tracked and not driven:
            return
        seen = {session_id: _seen(entry) for session_id, entry, _ in tracked}
        scan = self.hub.bindings.refine(await scan_holders())
        if not scan.complete:
            log.warning("the terminal holder scan was incomplete; control is left as it was")
        assigned = scan.assign(
            [
                SessionRef(
                    session_id,
                    # Only a CLI that names it is in a session an app launched: the person may run
                    # another one in the same directory.
                    cwd=entry.session.cwd if entry.session.origin != "remote" else None,
                    pid=entry.holder_pid,
                    identity=entry.holder_identity,
                )
                for session_id, entry, _ in tracked
            ]
        )
        for session_id, entry, mirror in tracked:
            running = mirror.busy if mirror is not None else False
            if entry.shared is not None:
                tailer = mirror.tailer if mirror is not None else None
                trigger = tailer.turn_trigger if tailer is not None else "terminal"
                end = _turn_end(tailer) if tailer is not None else TurnEnd()
                # A51: the CLI's own turn decides injecting; its subagents are shown.
                own = tailer.awaiting_reply if tailer is not None else False
                await self.hub.shared.tick(entry, own, trigger, end, working=running)
                continue
            if not scan.complete:
                continue
            if not self._as_looked_at(session_id, entry, seen[session_id]):
                continue
            holder = assigned.get(session_id)
            if holder is not None:
                entry.holder_pid = holder.pid
                entry.holder_identity = holder.identity
                await self.hub.terminal_holds(entry, True, running)
            elif entry.session.origin == "remote" and entry.session.control != "terminal":
                # Nobody is in it, and no app was told that somebody is: its state is its own.
                continue
            else:
                entry.holder_pid = None
                entry.holder_identity = None
                if mirror is not None:
                    # The CLI is gone, and so is everything it was running.
                    mirror.tailer.awaiting_reply = False
                    mirror.working = False
                await self.hub.terminal_holds(entry, False)
        if scan.complete:
            await self._yield_to_terminals(driven, scan, assigned)
            await self.hub.hang_up_abandoned(scan)

    def _own_claude_processes(self) -> list[SessionEntry]:
        """The Claude sessions the device runs a process of its own for (A58)."""
        return [
            entry
            for entry in self.hub.entries.values()
            if entry.session.agent == "claude"
            and entry.shared is None
            and self.hub.own_process(entry)
        ]

    async def _yield_to_terminals(
        self, driven: list[SessionEntry], scan: HolderScan, assigned: dict[str, Holder]
    ) -> None:
        """A terminal resumed a Claude session the device runs: the device's idle process goes.

        Two CLIs writing one transcript would interleave two conversations
        (A58: one writer). Only a CLI that names the session counts, by its
        argv or Claude Code's own record of it: a terminal in the same
        directory may be in any session of it. A device process in the middle
        of something is left alone.
        """
        taken = {holder.pid for holder in assigned.values()}
        for entry in driven:
            session_id = entry.session.session_id
            holder = next(
                (h for h in scan.holders if h.session_id == session_id and h.pid not in taken),
                None,
            )
            if holder is not None and await self._hand_over(entry, holder):
                taken.add(holder.pid)

    async def _hand_over(self, entry: SessionEntry, holder: Holder) -> bool:
        """Give a session to the terminal that took it, to the end even in a scan that is given up.

        Cut off half way, the device's process could run on with nobody to know of it, what its
        runner published would be published again from the transcript, and a session started from
        an app would go on as the device's own until the next scan.
        """
        handing = asyncio.create_task(self._let_terminal_take(entry, holder))
        try:
            return await asyncio.shield(handing)
        except asyncio.CancelledError:
            await asyncio.wait({handing})
            raise

    async def _let_terminal_take(self, entry: SessionEntry, holder: Holder) -> bool:
        if not await self.hub.release_process(entry):
            return False
        log.info("a terminal took a session the device held; stopped the device's process")
        entry.holder_pid = holder.pid
        entry.holder_identity = holder.identity
        await self.hub.terminal_holds(entry, True)
        return True

    async def _refresh_codex_control(self) -> None:
        """A rollout some Codex process writes is a terminal's; one nobody writes is nobody's.

        Every rollout's writers come from one look at the Codex processes there
        are. A rollout exactly one process writes names the terminal's process,
        which is what a close from an app ends (A61). A thread a terminal was
        found in is asked about as well when its rollout is not read here,
        until nobody writes it: the shared daemon, which knows such a thread,
        says nothing of a TUI with an app-server of its own (A81).
        """
        tracked: list[tuple[str, SessionEntry, CodexMirror | None, str]] = []
        for session_id, mirror in list(self._codex.items()):
            if self._codex_is_daemons(session_id):
                self._codex.pop(session_id, None)
                continue
            entry = self._live_entry(session_id, self._codex)
            if entry is not None:
                tracked.append((session_id, entry, mirror, mirror.tailer.path))
        daemon = self.codex_daemon if self.codex_daemon and self.codex_daemon.ready else None
        for entry, path in self._held_beyond("codex", self._codex):
            session_id = entry.session.session_id
            if daemon is None or not daemon.has_loaded(session_id):
                tracked.append((session_id, entry, None, path))
        if not tracked:
            return
        seen = {session_id: _seen(entry) for session_id, entry, _, _ in tracked}
        writers = await file_writers(rollouts.WRITERS)
        if not writers.complete:
            log.warning("the codex rollout writers could not be read; control is left as it was")
            return
        for session_id, entry, followed, path in tracked:
            if not self._as_looked_at(session_id, entry, seen[session_id]):
                continue
            procs = writers.of(path)
            if followed is None and daemon is not None:
                procs = in_terminals(procs)
            self._note_writer(entry, procs)
            running = followed is not None and followed.tailer.running
            await self.hub.terminal_holds(entry, bool(procs), running)

    @staticmethod
    def _note_writer(entry: SessionEntry, procs: tuple[Proc, ...]) -> None:
        """Remember the one process writing a session's file; several name none of them."""
        only = procs[0] if len(procs) == 1 else None
        entry.holder_pid = only.pid if only is not None else None
        entry.holder_identity = only.identity if only is not None else None

    # ----------------------------------------------------------------- tails

    async def _tail_loop(self) -> None:
        while True:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), TAIL_INTERVAL)
            if self._stopping:
                return
            self._wake.clear()
            # Never cut off: a read moves its file's mark on before the rows are published, so
            # a pass stopped in between would lose them, or publish them again after a restart.
            await run_round(self.tail_once, log, "terminal session tail failed", limit=None)

    async def tail_once(self) -> None:
        # Whoever begins to wait later may wait for a row that this pass has missed already.
        waiting = dict(self._reading_out)
        await self._adopt_attached()
        for session_id, claude_mirror in list(self._claude.items()):
            entry = self._live_entry(session_id, self._claude)
            if entry is None:
                continue
            if await self._tail_claude(session_id, entry, claude_mirror) and session_id in waiting:
                # There may be more: a pass takes so much of a file and no more.
                del waiting[session_id]
                self._wake.set()
        for through in waiting.values():
            through.set()
        for session_id, codex_mirror in list(self._codex.items()):
            if self._codex_is_daemons(session_id):
                self._codex.pop(session_id, None)
                continue
            entry = self._live_entry(session_id, self._codex)
            if entry is None:
                continue
            await self._tail_one(session_id, entry, codex_mirror.tailer)
        for session_id, grok_mirror in list(self._grok.items()):
            if self._grok_is_leaders(session_id):
                self._grok.pop(session_id, None)
                continue
            entry = self._live_entry(session_id, self._grok)
            if entry is None:
                continue
            await self._tail_one(session_id, entry, grok_mirror.tailer)
        await self._report_rosters()
        await self._read_titles()
        await self._mark_driven()

    async def _report_rosters(self) -> None:
        """Keep the list of subagents of every Claude session in the apps (A76)."""
        watched: dict[str, SessionEntry] = {}
        for session_id, entry in list(self.hub.entries.items()):
            if entry.session.agent != "claude" or entry.session.archived:
                continue
            if session_id in self._claude or entry.runner is not None:
                watched[session_id] = entry
        self._rosters.keep(watched)
        for entry in watched.values():
            transcript = await self._driven_transcript(entry)
            if transcript is not None:
                await self._rosters.report(entry, transcript)

    async def _mark_driven(self) -> None:
        """Keep the mark of every terminal session the device drives at its end.

        While the device drives a session a terminal started, its runner
        publishes what the session says and the transcript records the same
        rows. The mirror that takes the session back — once it is closed, after
        a restart — starts from this mark, so those rows never reach the apps a
        second time as the terminal's, while whatever a terminal writes after
        the device let go is still read.
        """
        for session_id, entry in list(self.hub.entries.items()):
            if entry.runner is None or entry.session.origin == "remote":
                continue
            path = await self._driven_transcript(entry)
            offsets.mark_end(self.hub.registry, session_id, path)

    async def _driven_transcript(self, entry: SessionEntry) -> str | None:
        """The file a driven session writes; a Claude one is looked for until found."""
        if entry.transcript is None and entry.session.agent == "claude":
            entry.transcript = await self._transcript_path(entry, entry.session.session_id)
        return entry.transcript

    async def _tail_one(self, session_id: str, entry: SessionEntry, tailer: Tailer) -> None:
        """Read what is new, then report turn state as those rows left it.

        Reading the flag first would report the previous pass's state, which
        closes a turn one tail interval after the message that started it.
        """
        rows = await asyncio.to_thread(tailer.read_new)
        if not rows:
            return
        await self._apply_rows(session_id, entry, tailer, rows)
        await self._after_rows(
            entry, tailer.busy, tailer.busy, _turn_trigger(tailer), _turn_end(tailer)
        )

    async def _tail_claude(
        self, session_id: str, entry: SessionEntry, mirror: ClaudeMirror
    ) -> bool:
        """The same, plus the subagents the session started (working means all of it).

        It says whether there were rows to read.

        The subagents are asked even when the transcript has not grown: the last
        one finishing is what ends the turn, and nothing the parent writes says
        so. Asking them is a `stat` per file, which is why it runs every tail
        interval; only a change of answer is published, so a session with work
        under way is not a summary every two seconds.
        """
        rows = await asyncio.to_thread(mirror.tailer.read_new)
        working = await asyncio.to_thread(mirror.subagents.working)
        self.hub.shared.note_subagents(entry, working)
        changed = working != mirror.working
        mirror.working = working
        settling = session_id in self._settling
        self._settling.discard(session_id)
        # Naming a session is not activity (A55), whoever typed it: a rename's own
        # rows, and every row while the device types one, keep the session where it is
        # listed. The rows are classified first, so the classifier sees every one.
        # Nor is a look at a session that showed nothing new, as at a restart (A86).
        names = mirror.tailer.only_names(rows)
        quiet = names or self.hub.shared.renaming(entry) or not (rows or changed)
        if rows:
            turns = mirror.tailer.turns
            await self._apply_rows(session_id, entry, mirror.tailer, rows)
            if mirror.tailer.turns != turns:
                self.hub.shared.turn_read(entry)
        await self._report_subagents(entry, mirror)
        if not rows and not changed and not settling:
            return False
        await self._after_rows(
            entry,
            mirror.tailer.awaiting_reply,
            mirror.busy,
            _turn_trigger(mirror.tailer),
            _turn_end(mirror.tailer),
            touch=not quiet,
        )
        return bool(rows)

    async def _report_subagents(self, entry: SessionEntry, mirror: ClaudeMirror) -> None:
        """Read the subagents' transcripts and tell the session what they show, after the main rows.

        Signs of life, and, only while a prompt or a question waits, the calls
        it may be about: theirs, and the main thread's own to tell it apart
        from. A result row of the main thread's closes its own prompt first,
        and a failure here costs the pass neither those rows, which are read for
        good, nor the turn state it still has to report.
        """
        try:
            if mirror.left and entry.shared is not None:
                seen = list(entry.shared.agents.seen)
                ended = await asyncio.to_thread(mirror.subagents.over, seen)
                self.hub.shared.agents_over(entry, ended)
                mirror.left = False
            if entry.shared is not None and entry.shared.agents.seen:
                written = await asyncio.to_thread(mirror.subagents.activity)
                await self.hub.shared.agents_alive(entry, written)
            asked = self.hub.shared.calls_wanted(entry)
            if asked is not None:
                calls = await asyncio.to_thread(mirror.subagents.calls, asked - LOOKBACK)
                rivals = await asyncio.to_thread(read_calls, mirror.tailer.path)
                await self.hub.shared.calls_seen(entry, calls, rivals)
        except Exception:
            log.exception("the subagents' transcripts could not be reported")

    async def _apply_rows(
        self, session_id: str, entry: SessionEntry, tailer: Tailer, rows: list[dict[str, Any]]
    ) -> None:
        for row in rows:
            for emit in spared(tailer.translate, row):
                await self._apply(entry, emit)
        self.hub.registry.set_kv(self._offset_key(session_id), str(tailer.offset))
        if isinstance(tailer, grok_sessions.GrokTailer):
            # Grok's `eventId` counter resumes a tail even when the file moved,
            # and is the same mark the leader reads when it joins (A28).
            grok_cursor.write(self.hub.registry, session_id, tailer.cursor)

    async def _after_rows(
        self,
        entry: SessionEntry,
        own: bool,
        working: bool,
        trigger: str,
        end: TurnEnd | None = None,
        *,
        touch: bool = True,
    ) -> None:
        """Report turn state as the rows just read left it.

        `own` is the session's own turn and `working` all of its work, the
        subagents' included. An attached session injects by the first and
        shows the second (A51); every other session shows the second. Rows that
        are not activity do not move the session up the list: `touch` is False.
        """
        if touch:
            entry.session.updated_at = now_ms()
        if entry.shared is not None:
            await self.hub.shared.tick(entry, own, trigger, end, working=working)
        elif entry.session.control == "terminal":
            await entry.channel.set_state("running" if working else "readonly")
        await entry.channel.publish_summary(touch=touch)

    async def _apply(self, entry: SessionEntry, emit: Any) -> None:
        if emit.kind in _CHANNEL_ECHOES:
            await self._channel_echo(entry, emit)
            return
        if emit.kind == transcripts.STEER_DELIVERED:
            # A51: the model has these steered messages; their bubbles are drawn now.
            ids = [str(item) for item in emit.fields.get("message_ids") or []]
            await self.hub.shared.steer_delivered(entry, ids)
            return
        if emit.kind == transcripts.QUEUE_MOVED:
            # A51: the CLI's queue or conversation moved, so a hold is not stale.
            await self.hub.shared.queue_moved(entry)
            return
        if emit.kind == transcripts.TITLE:
            await self._apply_title(
                entry,
                transcripts.Title(
                    text=str(emit.fields.get("title") or ""),
                    by_user=bool(emit.fields.get("by_user")),
                ),
            )
            return
        if emit.kind in {transcripts.SESSION_SETTINGS, GROK_SETTINGS}:
            # Amendment A17: what the terminal chose, from its own records.
            # `set_meta` publishes only the fields that actually changed.
            await entry.channel.set_meta(**self.hub.shared.settings_seen(entry, emit.fields))
            return
        if emit.kind == transcripts.QUESTION_ANSWERED:
            # Amendment A20: the terminal answered its own dialog first.
            if entry.shared is not None:
                await self.hub.shared.question_answered(entry, emit.fields.get("answers"))
            return
        if emit.kind == transcripts.COMMAND_OUTPUT:
            # Amendment A40: what the CLI said back, which is what confirms a
            # command the device typed. Never a block, whoever typed it.
            if entry.shared is not None:
                await self.hub.shared.command_output(entry, str(emit.fields.get("text") or ""))
            return
        if emit.kind == transcripts.OWN_CONTINUE:
            await self.hub.shared.own_continue(entry, emit.fields["word"])
            return
        if entry.shared is not None and emit.kind == "tool_call":
            status = str(emit.fields.get("status") or "")
            if status in {"succeeded", "failed"}:
                await self.hub.shared.tool_finished(
                    entry,
                    str(emit.fields.get("tool") or ""),
                    status == "failed",
                    emit.fields.get("input"),
                )
        if emit.kind == "todos":
            await entry.channel.publish_todos(list(emit.fields.get("items") or []))
            return
        if emit.kind == "subagents":
            await entry.channel.publish_subagents(emit.fields.get("subagents"))
            return
        # Amendment A40: a `terminal` row may be the device's own keystrokes
        # coming back. A command it typed is not the person speaking, and the
        # app already has the bubble it asked for.
        if (
            emit.kind == "user_message"
            and emit.fields.get("source") == "terminal"
            and entry.shared is not None
            and await self.hub.shared.typed_command(entry, str(emit.fields.get("text") or ""))
        ):
            return
        if emit.kind == "user_message":
            # A51: the conversation moved, so a hold in the CLI's queue is not stale.
            await self.hub.shared.queue_moved(entry)
        if emit.kind == "user_message" and emit.fields.get("source") != "agent":
            # A session is named after its first message, and a teammate's
            # report is not one the person sent (amendment A30).
            await self._name_after(entry, emit.fields)
        await entry.channel.emit(emit.kind, **emit.fields)

    @staticmethod
    async def _name_after(entry: SessionEntry, message: dict[str, Any]) -> None:
        """The words of a message name its session, or its files when it has none (A49)."""
        files = message.get("attachments")
        await titles.from_prompt(
            entry.channel,
            str(message.get("text") or ""),
            files if isinstance(files, list) else None,
        )

    async def _channel_echo(self, entry: SessionEntry, emit: Any) -> None:
        """Internal transcript signals about our own injections; never published."""
        message_id = str(emit.fields.get("message_id") or "")
        if not message_id:
            return
        if emit.kind == transcripts.CHANNEL_DELIVERED:
            await self.hub.shared.echo_delivered(entry, message_id)
        elif emit.kind == transcripts.CHANNEL_QUEUED:
            await self.hub.shared.echo_queued(entry, message_id)
        elif emit.kind == transcripts.CHANNEL_DROPPED:
            await self.hub.shared.echo_dropped(entry, message_id)
        elif emit.kind == transcripts.CHANNEL_PULLED:
            await self.hub.shared.echo_pulled(entry, message_id)
        else:
            await self.hub.shared.echo_absorbed(entry, message_id)


_CHANNEL_ECHOES = {
    transcripts.CHANNEL_DELIVERED,
    transcripts.CHANNEL_QUEUED,
    transcripts.CHANNEL_DROPPED,
    transcripts.CHANNEL_PULLED,
    transcripts.CHANNEL_ABSORBED,
}
