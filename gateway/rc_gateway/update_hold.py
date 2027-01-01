"""What starts work waits while a device is asked to update, and while it does (A86, §2.5).

An update restarts the device's client. A request that starts work must not reach the device while
the question is open, or the answer would be about a moment that has passed, nor while the device
installs, because the restart would cut the work short. So it waits here: from the moment a
``device.update`` is queued for a device until the device refuses it, leaves it unanswered, fails to
install, comes back without it or is gone.

What arrives meanwhile is sent on in the order it came. Its time counts from its arrival at the
gateway. A message or a new session goes out after ``HOLD_SECONDS`` whatever the device does. What
would do harm that late is refused after ``BRIEF_HOLD_SECONDS`` instead, wherever it stands.

Nothing waits together with the socket it came over, so what follows it there, a Stop above all,
goes out at once. What waits is bounded for that reason: in number for a device, in size for an
account and for all of them. A request that finds no room is refused at once.

The hub reports every step of an update here and asks before it sends. Nothing here reads a request.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from .budget import ACCOUNT_HELD_BYTES, HELD_BYTES
from .frames import ERROR_AGENT_UNAVAILABLE
from .logging import logger

log = logger("rc_gateway.update_hold")

#: The longest a message or a new session waits. The web app gives a request up after 65 s, so one
#: sent on later would act on the device after the person was told that it failed.
HOLD_SECONDS = 60.0
#: The longest a command, a take over or a new terminal waits. The native apps give those up after
#: 20 s.
BRIEF_HOLD_SECONDS = 15.0
#: How many requests wait for one device. Well under the 256 frames a device's queue takes, which
#: all of them reach at once when the hold ends.
MAX_HELD = 64

#: What a request is refused with while its device updates, in the device's own words.
UPDATING_MESSAGE = "this device is updating; try again in a moment"

#: A ``device.update``, by whom it is from and its id.
UpdateRequest = tuple[str, str]


@dataclass(eq=False)
class HeldRequest:
    """One request that waits for a device's update to be over."""

    #: The account it is from, and the memory its text takes, in bytes.
    account: str
    size: int
    #: The session whose closing takes it out of the line. Empty for one that is for none.
    session_id: str
    #: When it reached the gateway, on the monotonic clock.
    arrived: float
    #: Whether it is refused when it has waited ``BRIEF_HOLD_SECONDS``, and never sent after that.
    brief: bool
    #: Sends it, given itself. False when something holds it back again and it has to wait on.
    send: Callable[[HeldRequest], Awaitable[bool]]
    #: Answers it with an error code and a message, in place of the device.
    refuse: Callable[[str, str], Awaitable[None]]
    #: Set once it has left the line: sent, refused or given up.
    over: asyncio.Event = field(default_factory=asyncio.Event)


class _Hold:
    """Why the requests for one device wait, and the requests that do."""

    def __init__(self) -> None:
        #: The ``device.update``s on their way to the device that it has not answered.
        self.asked: set[UpdateRequest] = set()
        #: It accepted one, and has neither come back without it nor failed.
        self.installing = False
        #: Its link dropped and may come back (A13). What waits already waits for that as well.
        self.away = False
        self.line: list[HeldRequest] = []
        #: Set whenever the sender has to look again.
        self.changed = asyncio.Event()
        #: Lets go of what is in the line. Runs while there is anything in it.
        self.sender: asyncio.Task[None] | None = None

    @property
    def on(self) -> bool:
        """Whether an update holds back what starts work."""
        return self.installing or bool(self.asked)


class _Room:
    """The memory that what waits may take, for one account and for all of them."""

    def __init__(self) -> None:
        self._taken: Counter[str] = Counter()

    def claim(self, account: str, size: int) -> bool:
        if self._taken[account] + size > ACCOUNT_HELD_BYTES:
            return False
        if self._taken.total() + size > HELD_BYTES:
            return False
        self._taken[account] += size
        return True

    def release(self, account: str, size: int) -> None:
        self._taken[account] -= size
        if not self._taken[account]:
            del self._taken[account]


class UpdateHolds:
    """The hold of every device that is asked to update, or updates."""

    def __init__(
        self, seconds: float = HOLD_SECONDS, brief_seconds: float = BRIEF_HOLD_SECONDS
    ) -> None:
        self._seconds = seconds
        self._brief_seconds = brief_seconds
        self._holds: dict[str, _Hold] = {}
        self._room = _Room()

    # ---- what becomes of an update ----

    def begin_ask(self, device_id: str, request: UpdateRequest) -> None:
        """A ``device.update`` is queued for the device."""
        self._holds.setdefault(device_id, _Hold()).asked.add(request)

    def end_ask(self, device_id: str, request: UpdateRequest) -> None:
        """One is over, answered or given up. Another, or an update under way, holds on."""
        hold = self._holds.get(device_id)
        if hold is not None:
            hold.asked.discard(request)
            self._settle(device_id, hold)

    def begin_install(self, device_id: str) -> None:
        """The device installs: it has just accepted an update, or is back in the middle of one."""
        hold = self._holds.setdefault(device_id, _Hold())
        hold.installing = True
        hold.away = False

    def end_install(self, device_id: str) -> None:
        """The update the device accepted came to nothing."""
        hold = self._holds.get(device_id)
        if hold is not None:
            hold.installing = False
            self._settle(device_id, hold)

    def lose_link(self, device_id: str) -> None:
        """The device's link dropped, and it may come back."""
        hold = self._holds.get(device_id)
        if hold is not None:
            hold.away = True

    def end(self, device_id: str) -> None:
        """The device is back without an update, or gone: whatever held its requests is over."""
        hold = self._holds.get(device_id)
        if hold is not None:
            hold.asked.clear()
            hold.installing = hold.away = False
            self._settle(device_id, hold)

    def stop(self) -> None:
        """The gateway stops. Nothing that waits is sent any more, and nobody waits for it."""
        for device_id, hold in self._holds.items():
            if hold.sender is not None:
                hold.sender.cancel()
            for held in list(hold.line):
                self._leave(device_id, hold, held)
        self._holds.clear()

    # ---- the requests ----

    def keeps(self, device_id: str) -> bool:
        """Whether what starts work has to wait now: for an update, or behind what waits already."""
        hold = self._holds.get(device_id)
        return hold is not None and (hold.on or bool(hold.line))

    def blocks(self, device_id: str, held: HeldRequest) -> bool:
        """Whether a request whose turn had come has to wait on after all."""
        hold = self._holds.get(device_id)
        return hold is not None and not self._may_go(hold, held)

    def add(self, device_id: str, held: HeldRequest) -> bool:
        """Put a request that has to wait at the end of the line. False when it finds no room."""
        hold = self._holds[device_id]
        if len(hold.line) >= MAX_HELD or not self._room.claim(held.account, held.size):
            log.warning(
                "request refused: no room to wait for an update",
                device_id=device_id,
                waiting=len(hold.line),
                bytes=held.size,
            )
            return False
        hold.line.append(held)
        hold.changed.set()
        if hold.sender is None:
            hold.sender = asyncio.create_task(self._send_line(device_id, hold))
        return True

    def take(self, device_id: str, session_id: str) -> list[HeldRequest]:
        """Take what waits for one session out of the line, for whoever closes that session."""
        hold = self._holds.get(device_id)
        if hold is None:
            return []
        taken = [held for held in hold.line if held.session_id == session_id]
        for held in taken:
            self._leave(device_id, hold, held)
        return taken

    async def _send_line(self, device_id: str, hold: _Hold) -> None:
        """Let go of what waits for one device, each when nothing holds it or its time is over."""
        while hold.line:
            hold.changed.clear()
            held = next((held for held in hold.line if self._may_go(hold, held)), None)
            if held is not None:
                await self._let_go(device_id, hold, held)
                continue
            wait = min(self._until(held) for held in hold.line) - time.monotonic()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(hold.changed.wait(), timeout=wait)
        hold.sender = None
        self._settle(device_id, hold)

    async def _let_go(self, device_id: str, hold: _Hold, held: HeldRequest) -> None:
        try:
            if held.brief and self._is_late(held):
                self._leave(device_id, hold, held)
                await held.refuse(ERROR_AGENT_UNAVAILABLE, UPDATING_MESSAGE)
            elif await held.send(held):
                self._leave(device_id, hold, held)
        except Exception:
            # One request that fails must not keep back those behind it.
            log.exception("held request failed", device_id=device_id)
            self._leave(device_id, hold, held)

    def _may_go(self, hold: _Hold, held: HeldRequest) -> bool:
        return self._is_late(held) or not (hold.on or hold.away)

    def _is_late(self, held: HeldRequest) -> bool:
        return time.monotonic() >= self._until(held)

    def _until(self, held: HeldRequest) -> float:
        return held.arrived + (self._brief_seconds if held.brief else self._seconds)

    def _leave(self, device_id: str, hold: _Hold, held: HeldRequest) -> None:
        """Take one out of the line, unless it has left already, and give its room back."""
        if held.over.is_set():
            return
        hold.line.remove(held)
        hold.changed.set()
        self._room.release(held.account, held.size)
        held.over.set()
        log.info(
            "request waited for an update",
            device_id=device_id,
            ms=int((time.monotonic() - held.arrived) * 1000),
        )

    def _settle(self, device_id: str, hold: _Hold) -> None:
        """Have the line looked at again, and forget a hold that nobody needs."""
        hold.changed.set()
        if not hold.on and hold.sender is None:
            self._holds.pop(device_id, None)
