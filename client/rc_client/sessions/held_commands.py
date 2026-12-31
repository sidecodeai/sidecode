"""The slash commands sent to an attached Claude terminal, now or in their turn (A80, A85).

A message goes into a terminal through the channel, and at a turn's end a hook hands it over. A
command is typed (`typist.py`), which takes an idle CLI and a keyboard nobody is using. So the one
at the head of the queue is typed when the transcript shows the turn over, no hook hands it over,
and what stands behind it waits until the CLI is through with it. Subagents and background tasks
hold it back as little as they do a message (A51).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from functools import partial
from typing import TYPE_CHECKING, Any

from ..agents.claude import live
from ..errors import RcError
from .command_lines import CommandLine, give_up, named
from .queue import ahead, hold, next_message
from .typist import UNSENT, MayHaveRun, Typist, untypeable

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .hub import SessionEntry
    from .shared import SharedControl, SharedState

# How long somebody may be using the terminal of an idle CLI before a command is given up.
IN_USE_LIMIT = 60.0
# How long Claude Code has to be idle to be through with a command: between a turn's end and the
# next line of its own queue it is so for a moment.
IDLE_LASTS_MS = 2000


class HeldCommands:
    """`SharedControl`'s commands. Whoever calls holds the session's lock."""

    def __init__(self, control: SharedControl) -> None:
        self.control = control

    async def send(
        self,
        entry: SessionEntry,
        command: CommandLine,
        mode: str,
        request_id: str,
        queue_ts: int | None,
        wait: Callable[[int | None], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        """Type a command that came as a message, or have it `wait` its turn in the queue.

        A line that no terminal takes is refused, and so is any where the device cannot type into
        this one, or could not look at it first when the command's turn comes. `interrupt` presses
        Escape as Stop does, and is refused where Stop is; the command is next once the transcript
        shows that the turn has ended.
        """
        control, state = self.control, entry.shared
        if state is None:
            raise RcError("conflict", "the session is no longer attached")
        reason = untypeable(command.text)
        if reason is not None:
            raise RcError("bad_request", reason)
        typist = self._typist(entry)
        first = mode == "interrupt" or (mode == "auto" and not entry.queue and not state.steers)
        now = first and control.deliverable(state)
        if not now:
            typist.can_wait()
        if mode == "interrupt":
            await control.interrupt(entry)
            queue_ts = ahead(entry.queue)
        await entry.channel.revive()
        if now:
            await self.type(entry, command, request_id)
            return {"accepted": "sent"}
        held = await wait(queue_ts)
        await control.drain_locked(entry)
        return held

    async def type(self, entry: SessionEntry, command: CommandLine, request_id: str) -> None:
        """Type a command the session offers into its terminal, and draw it (A40, A80)."""
        listed = await self._listed(entry, command)
        bubble = partial(self._draw, entry, listed, request_id or str(uuid.uuid4()))
        await self._enter(entry, listed, bubble)

    @staticmethod
    def something_before(entry: SessionEntry) -> bool:
        """Whether a command that comes now has to wait: for what is held, or for the CLI.

        That can be at work though no turn shows it, at a command it was sent for example.
        """
        state = entry.shared
        if state is None:
            return False
        at_work = state.busy or state.busy_typing or state.commanding
        return at_work or bool(entry.queue or state.steers)

    async def come_first(self, entry: SessionEntry, state: SharedState) -> bool:
        """Type the command at the queue's head; True while what stands behind it has to wait.

        One that cannot run is given up, and the queue goes on.
        """
        while entry.queue and next_message(entry.queue) is None:
            if entry.shared is not state or not self.control.deliverable(state):
                return True
            if await self._try(entry, entry.queue[0]):
                return True
        return entry.shared is not state or not self.control.deliverable(state)

    async def lapse(self, entry: SessionEntry, state: SharedState) -> None:
        """Wait no longer for a command that is over though no row came (A85).

        Escape in the terminal ends a `/compact` that way, and only Claude Code's own record of the
        process tells. It is read while something waits for the command alone, and at no other time.
        The row is still the command's, should it come.
        """
        echo = state.echo
        if echo is None or echo.entered_ms is None or not echo.under_way:
            return
        if state.busy or not (entry.queue or state.steers):
            return
        pid, session_id = state.attachment.pid, entry.session.session_id
        since = await asyncio.to_thread(live.idle_since, pid, session_id)
        if since is None or not echo.entered_ms < since <= self.control.clock() - IDLE_LASTS_MS:
            return
        echo.passed = True
        if state.typed is echo:
            state.typed = None

    @staticmethod
    def pause(entry: SessionEntry) -> None:
        """The CLI is at work: the time its terminal may be in use begins anew after that."""
        if entry.queue:
            entry.queue[0].pop("in_use_since", None)

    @staticmethod
    def forget_terminal(entry: SessionEntry) -> None:
        """The CLI is gone: how its terminal was found says nothing of the next one."""
        for item in entry.queue:
            item.pop("in_use_since", None)
            item.pop("unsent_at", None)

    # ------------------------------------------------------------------ one try

    def _typist(self, entry: SessionEntry) -> Typist:
        return Typist(entry, self.control.terminal(entry), self.control)

    async def _publish(self, entry: SessionEntry) -> None:
        await entry.channel.publish_queue(self.control.hub.queue_snapshot(entry))

    async def _listed(self, entry: SessionEntry, command: CommandLine) -> CommandLine:
        """The command as the terminal's Claude Code lists it, which may take seconds to say so."""
        listed = await self.control.hub.agents_commands(entry)
        return named(entry.session.agent, listed, command)

    async def _enter(
        self, entry: SessionEntry, command: CommandLine, bubble: Callable[[], Awaitable[None]]
    ) -> None:
        await self._typist(entry).command(command.text, bubble, command.aliases)

    @staticmethod
    async def _draw(entry: SessionEntry, command: CommandLine, block_id: str) -> None:
        await entry.channel.emit(
            "user_message", block_id=block_id, text=command.text, source="remote"
        )

    async def _draw_held(self, entry: SessionEntry, item: dict[str, Any]) -> None:
        """Draw one that has left the queue, which goes out first: no app shows it in both."""
        item["drawn"] = True
        await self._publish(entry)
        await self._draw(entry, item["command"], str(item["id"]))

    async def _try(self, entry: SessionEntry, item: dict[str, Any]) -> bool:
        """Type the command at the queue's head; False when the queue goes on without it.

        It can be removed and edited until its letters go, so it stays in the queue until then.
        """
        refusal = await _refusal(self._ready(entry, item))
        if not entry.queue or entry.queue[0] is not item:
            return False
        entry.queue.pop(0)
        if refusal is None:
            bubble = partial(self._draw_held, entry, item)
            refusal = await _refusal(self._enter(entry, item["command"], bubble))
            if refusal is not None and item.get("drawn"):
                # Its row was read while the script still looked at the screen: it ran.
                refusal = None
        if refusal is not None and self._may_wait(item, refusal):
            hold(entry.queue, item, int(item["ts"]))
            if entry.session.queued != len(entry.queue):
                # The queue went out while the command was not in it: another entry was removed.
                await self._publish(entry)
            return True
        if refusal is not None:
            await self._give_up(entry, item, refusal)
        return refusal is None

    async def _ready(self, entry: SessionEntry, item: dict[str, Any]) -> None:
        """Ask for the list, then look at the prompt box: somebody may open a picker meanwhile.

        A box that holds somebody's words is found by typing the command's letters behind them and
        taking them back, which is done once and then not before they have used the keyboard.
        """
        item["command"] = await self._listed(entry, item["command"])
        link, found = self.control.terminal(entry), item.get("unsent_at")
        if found is not None and (await link.state()).idle_for > time.monotonic() - float(found):
            raise RcError("conflict", UNSENT)
        await Typist(entry, link, self.control).at_the_prompt()

    @staticmethod
    def _may_wait(item: dict[str, Any], refusal: RcError) -> bool:
        """Whether a command is tried again: the terminal is in use, and not for a minute yet."""
        if refusal.code != "conflict" or isinstance(refusal, MayHaveRun):
            return False
        now = time.monotonic()
        if refusal.message == UNSENT:
            item["unsent_at"] = now
        return now - float(item.setdefault("in_use_since", now)) < IN_USE_LIMIT

    async def _give_up(self, entry: SessionEntry, item: dict[str, Any], refusal: RcError) -> None:
        echo = entry.shared.echo if entry.shared is not None else None
        if isinstance(refusal, MayHaveRun) and echo is not None:
            # Drawn by the claim on its row, which may still come and is then not drawn again.
            await echo.show()
        else:
            await self._publish(entry)
        await give_up(entry.channel, item, refusal)


async def _refusal(step: Awaitable[None]) -> RcError | None:
    """What a step was refused with, if it was."""
    try:
        await step
    except RcError as exc:
        return exc
    return None
