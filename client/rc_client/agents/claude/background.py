"""Sessions Claude Code keeps running in the background, with no terminal of a person's (A72).

Claude Code goes on running a session when its terminal goes: the CLI is then a process under a
supervisor of Claude Code's own, on a terminal of its own, with the device's channel bridge in it
as in any other. Its record says so (`live.py`). Such a session is attached, driven and answered
like one in a terminal, with two differences.

It is stopped with `claude stop`, which keeps its conversation. It is never sent a signal: the
process is its supervisor's.

And one nobody has said anything in is not a session to anybody. Whoever opens a window and closes
it again leaves one behind for about an hour, an untitled row with nothing in it. Its bridge is
kept aside instead, and nothing is announced, until somebody uses the session after all: then the
bridge is put in it, as its registering would have.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from ... import helper_process
from ...child_env import sanitized_child_env
from ...errors import RcError
from ...logging_setup import logger
from ...sessions import ending
from . import live, runtime

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from ...sessions.attach import Attachment, SessionStart
    from ...sessions.hub import SessionEntry, SessionHub
    from ..registry import CloseSpec

log = logger("rc_client.claude.background")

# How much of a close's time is kept back from `claude stop`, to see the process go after it.
SEE_IT_GO = 1.0


async def stop(spec: CloseSpec, pid: int, job_id: str) -> bool:
    """Have Claude Code stop a background session, and say whether its process is gone in time."""
    binary = await asyncio.to_thread(runtime.resolve_binary)
    if binary is None:
        raise RcError("unsupported", ending.CANNOT)
    left = spec.deadline - asyncio.get_running_loop().time()
    if await _claude_stop(binary, job_id, max(0.0, left - SEE_IT_GO)):
        return await ending.wait(spec, pid)
    # The process has the last word all the same: the session may have ended by itself meanwhile,
    # and a command that has done its work can be kept from ending by what it started.
    return await spec.process_ended(pid, SEE_IT_GO)


async def _claude_stop(binary: str, job_id: str, timeout: float) -> bool:
    """Run `claude stop`, and say whether it says that it has stopped the session."""
    try:
        done = await helper_process.run_helper(
            binary, "stop", job_id, timeout=timeout, env=sanitized_child_env()
        )
    except (TimeoutError, OSError) as exc:
        log.warning("claude stop did not run to its end", error=type(exc).__name__)
        return False
    if done.code != 0:
        log.warning("claude stop did not stop a background session", code=done.code)
    return done.code == 0


class QuietBridges:
    """The bridges of background sessions nobody has said anything in yet, by their CLI's pid."""

    def __init__(self, hub: SessionHub) -> None:
        self._hub = hub
        self._bridges: dict[int, Attachment] = {}
        # Held while a bridge is put in its session, and which one that is: whoever else would put
        # it there waits, and finds it done.
        self._placing = asyncio.Lock()
        self._on_its_way: Attachment | None = None

    def keep(self, attachment: Attachment) -> None:
        """Keep a bridge aside, instead of any its CLI registered before."""
        previous = self._bridges.get(attachment.pid)
        self._bridges[attachment.pid] = attachment
        if previous is not None and previous is not attachment:
            previous.detach()

    async def closed(self, attachment: Attachment) -> bool:
        """Let go of a bridge that has closed; False when it may be in a session to hand back.

        One on its way into its session is waited for, and is in it then. Its connection hands the
        session back, as any bridge's does, and not the scan, which can be cut off.
        """
        if self._on_its_way is not attachment:
            return self._forget(attachment)
        async with self._placing:
            return False

    def _forget(self, attachment: Attachment) -> bool:
        if self._bridges.get(attachment.pid) is not attachment:
            return False
        del self._bridges[attachment.pid]
        return True

    def follow(self, start: SessionStart) -> None:
        """The CLI of a bridge kept here has moved to another session, as its hook says."""
        attachment = self._bridges.get(start.pid)
        if attachment is not None:
            attachment.session_id = start.session_id

    def clear(self) -> None:
        bridges = list(self._bridges.values())
        self._bridges.clear()
        for attachment in bridges:
            attachment.detach()

    async def wake(self, session_id: str) -> None:
        """Something is under way in this session: a bridge kept aside for it is put in it now."""
        for attachment in list(self._bridges.values()):
            if attachment.session_id == session_id and not self._attached(session_id):
                await self._place(attachment)

    async def sweep(self) -> None:
        """Put every bridge kept here in its session whose session has a conversation by now."""
        await self._take_back()
        for attachment in list(self._bridges.values()):
            session_id = attachment.session_id
            if not self._attached(session_id) and not self._hub.never_used(session_id):
                await self._place(attachment)

    def _attached(self, session_id: str) -> bool:
        """Whether a bridge is in this session, as the one of the terminal it had can still be."""
        entry = self._hub.entries.get(session_id)
        return entry is not None and entry.shared is not None

    async def _place(self, attachment: Attachment) -> None:
        async with self._placing:
            if self._bridges.get(attachment.pid) is not attachment:
                return
            self._on_its_way = attachment
            try:
                await self._hub.attach_in_session(attachment)
            except BaseException:
                # Cut off half way it is neither here nor there. Closed, it dials again.
                attachment.detach()
                raise
            finally:
                self._on_its_way = None
                self._forget(attachment)

    async def _take_back(self) -> None:
        """Withdraw a session announced before Claude Code's record said what runs it.

        Its bridge closes with it, dials again at once, and is kept here then.
        """
        quiet = [entry for entry in self._hub.entries.values() if self._is_quiet(entry)]
        records = await asyncio.to_thread(live.read_records) if quiet else {}
        for entry in quiet:
            state = entry.shared
            pid = state.attachment.pid if state is not None else 0
            if state is None or pid not in records or not records[pid].background:
                continue
            process = await self._hub.process_start(pid)
            record = live.verified(records, pid, process, state.attachment.job_id)
            if record is None or entry.shared is not state or not self._is_quiet(entry):
                continue
            try:
                await self._hub.withdraw(entry)
            finally:
                # Withdrawing closes it. Cut off, it must not stay open in no session.
                state.attachment.detach()

    def _is_quiet(self, entry: SessionEntry) -> bool:
        """Whether a bridge is in this session and nothing has been said or begun in it."""
        state = entry.shared
        if state is None or state.hooked:
            return False
        return self._hub.never_used(entry.session.session_id)
