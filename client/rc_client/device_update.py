"""Serving `device.update`: whether the client can be replaced now, and what waits (A22, A86).

An update ends with a restart of the client, and what that would cut short holds it back: a session
the client runs the agent of itself and that works or waits on the person, an open device terminal,
and whatever the client is doing at that moment (`sessions/busy.py`). On a computer that always has
work the moment in which none of that is so can be as short as the one between two queued messages.
So where the gateway asks for it, the client looks for the moment itself, also before it starts the
next queued message, says `update.ready`, and keeps the moment for the request that follows: for a
few seconds nothing starts by itself.

From the accepted request to the restart nothing new starts at all. A request that would start work
is refused, and what waits in Up next goes out through the next client. That ends with a failed
update, and after `INSTALL_LIMIT` whatever became of the updater.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from functools import partial
from typing import TYPE_CHECKING, Any

from .agents.base import outlives
from .build import as_digest, read_build
from .errors import STOPPING, RcError, Updating
from .logging_setup import logger
from .rounds import run_round
from .sessions.busy import busy_sessions
from .sessions.queue import next_message
from .update import log_tail, spawn_self_update

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .gateway import Handler
    from .sessions.hub import SessionEntry, SessionHub
    from .terminal import TerminalManager

log = logger("rc_client.device_update")

# How often the client looks whether anything still holds back an update the gateway waits with.
LOOK_EVERY = 1.0
# How long the moment is kept for the request, and how long after it the next one is offered.
KEPT_FOR = 5.0
SAY_AGAIN = 30.0
# How long an accepted update keeps new work out. The gateway gives an update up after as long, and
# an updater that hangs must not keep the computer from its work.
INSTALL_LIMIT = 300.0
# How long the service manager has to restart this client once the updater has done its part. A
# client that no service manager runs goes on with the old build after that.
RESTART_WAIT = 60.0
# The requests that start work, which a restart would cut short.
STARTS_WORK = frozenset(
    {"session.create", "session.send", "session.command", "session.takeover", "terminal.open"}
)
FROM_SOURCE = "this client was installed from source; update it on the host"
NOT_RESTARTED = (
    "the new version is installed, but nothing has restarted rc-client; restart it on the computer"
)

Publish = Callable[[dict[str, Any]], Awaitable[None]]


class DeviceUpdate:
    """An update of this client, from the request for it to the restart."""

    def __init__(self, hub: SessionHub, terminals: TerminalManager, publish: Publish) -> None:
        self._hub = hub
        self._terminals = terminals
        self._publish = publish
        # The build this process runs. The record on disk is ahead of it from the installation to
        # the restart, and for longer where nothing restarts the client.
        self.build = read_build()
        # An accepted update keeps new work out, and what follows the updater to its end.
        self.installing = False
        self._install_task: asyncio.Task[None] | None = None
        # How many requests that start work are being served.
        self._starting = 0
        # The build the gateway waits to install, until this client can take it, and what looks
        # for that moment.
        self._wanted: str | None = None
        self._watch: asyncio.Task[None] | None = None
        self._next_word = 0.0
        # Ends the time the moment is kept, and the sessions whose messages wait meanwhile.
        self._kept: asyncio.TimerHandle | None = None
        self._waiting: set[str] = set()

    # ------------------------------------------------------------- requests

    async def request(self, params: dict[str, Any]) -> dict[str, Any]:
        """`device.update`: install the build the gateway serves, unless that cuts work short."""
        requested = as_digest(str(params.get("build") or ""))
        if requested is None:
            raise RcError("bad_request", "build must be a SHA-256 hex digest")
        if requested != self._wanted:
            self._wanted = None
        if self.build is None:
            raise RcError("unsupported", FROM_SOURCE)
        if self.build == requested:
            raise RcError("conflict", "already on this build")
        if self._install_task is not None and not self._install_task.done():
            raise RcError("conflict", "an update is already running")
        if self._hub.closing:
            # The next client says `hello` with the build it runs, and is asked then.
            raise RcError("conflict", STOPPING)
        in_use = self._in_use()
        if in_use is not None:
            if params.get("notify") is True:
                self._wait_for(requested)
            self._let_go()
            raise RcError("conflict", in_use)
        self._wanted = None
        self.installing = True
        self._install_task = asyncio.create_task(self._install(requested), name="self-update")
        return {"accepted": True, "from": self.build}

    def starting(self, handler: Handler) -> Handler:
        """The handler of a request that starts work, which an update under way refuses."""

        async def handle(frame: dict[str, Any]) -> dict[str, Any]:
            if self.installing:
                raise Updating
            self._starting += 1
            try:
                return await handler(frame)
            finally:
                self._starting -= 1

        return handle

    def _in_use(self) -> str | None:
        """What a restart would cut short now, as the refusal says it; None when nothing."""
        busy = max(busy_sessions(self._hub.entries.values()), self._starting)
        if busy:
            return f"{busy} session{'s are' if busy > 1 else ' is'} running"
        # A38: a shell ends with the daemon, and nothing in the gateway's index shows one.
        opened = self._terminals.count
        if opened:
            return f"{opened} terminal{'s are' if opened > 1 else ' is'} open"
        return None

    # ----------------------------------------------------------- the moment

    def new_link(self) -> None:
        """What the gateway waited for ends with the connection it asked over."""
        self._wanted = None
        self._let_go()

    def _wait_for(self, build: str) -> None:
        """Look for the moment in which the refused build can go in, and tell the gateway.

        A request for another build ends that, whoever sends it.
        """
        self._wanted = build
        if self._watch is None or self._watch.done():
            self._watch = asyncio.create_task(self._look_out(), name="update-watch")

    async def _look_out(self) -> None:
        while self._wanted is not None:
            await asyncio.sleep(LOOK_EVERY)
            await self._offer()

    async def _offer(self) -> bool:
        """Say `update.ready` and keep the moment, where nothing holds the update back any more."""
        now = time.monotonic()
        if self._wanted is None or now < self._next_word or self._in_use() is not None:
            return False
        self._next_word = now + SAY_AGAIN
        self._kept = asyncio.get_running_loop().call_later(KEPT_FOR, self._let_go)
        log.info("nothing holds the update back any more")
        await self._publish({"type": "update.ready", "build": self._wanted})
        return True

    async def holds(self, entry: SessionEntry) -> bool:
        """Whether what this client would send to a session by itself waits for the update.

        Not where the agent goes on without the client, but for a command while an update installs:
        it is typed into a terminal, and the restart could come between its keys. What waits is
        drained again when nothing came of the update (`_let_go`).
        """
        if entry.shared is not None or outlives(entry.runner):
            typed = entry.shared is not None and entry.queue and next_message(entry.queue) is None
            if not (self.installing and typed):
                return False
        elif not self.installing and self._kept is None and not await self._offer():
            return False
        self._waiting.add(entry.session.session_id)
        return True

    def _let_go(self) -> None:
        """Keep the moment no longer. What waited goes on, unless an update is under way."""
        kept, self._kept = self._kept, None
        if kept is not None:
            kept.cancel()
        if self.installing:
            return
        waiting, self._waiting = self._waiting, set()
        for session_id in waiting:
            entry = self._hub.entries.get(session_id)
            if entry is not None:
                self._hub.schedule_drain(entry)

    # ---------------------------------------------------------- the update

    async def _install(self, build: str) -> None:
        """Hold new work back until the restart, or until it is clear that none comes."""
        limit = asyncio.get_running_loop().call_later(INSTALL_LIMIT, self._serve_again)
        try:
            follow = partial(self._follow, build)
            await run_round(follow, log, "an update could not be followed", limit=None)
        finally:
            limit.cancel()
        self._serve_again()

    def _serve_again(self) -> None:
        """Take new work again: the update has failed, or takes longer than anybody waits for it."""
        self.installing = False
        self._let_go()

    async def _follow(self, build: str) -> None:
        """Watch the detached updater: its last step restarts this client, unless it fails."""
        failure = await self._run_updater(build)
        if failure is not None:
            await self._publish({"type": "update.failed", "message": failure})
            return
        await asyncio.sleep(RESTART_WAIT)
        log.warning("the update is installed, and nothing has restarted this client")
        await self._publish({"type": "update.failed", "message": NOT_RESTARTED})

    @staticmethod
    async def _run_updater(build: str) -> str | None:
        """Why the updater did not install the build; None when it did."""
        try:
            process = await spawn_self_update(build)
        except (OSError, RcError) as exc:
            log.warning("the updater could not start", error=type(exc).__name__)
            return "the updater could not start"
        return None if await process.wait() == 0 else log_tail()

    async def stop(self) -> None:
        """The client stops, for the update's restart or otherwise. The updater runs on."""
        self._wanted = None
        for task in (self._watch, self._install_task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        if self._kept is not None:
            self._kept.cancel()
