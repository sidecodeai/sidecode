"""Ceilings on the bytes of large frames in flight.

Two kinds of frame are large. A file of any size goes up in pieces of at most 512 KiB (A78), which
the gateway passes on one by one, so it never holds more of a file than the pieces on their way.
They have a budget for each device, which keeps a slow computer from filling its queue and losing
its link, and one for the gateway. A piece that finds no room is answered ``timeout``, and the app
asks again a moment later.

An app or a device from before A78 has the files inside the message: §5 lets one ``session.send``
carry eight of 6 MiB, which base64 inflates to a 64 MiB wire frame. Forwarding one holds the parsed
payload and the string queued for the device at the same time. It was measured through this path at
128 MiB of live allocation when it is queued and a 142 MiB peak. The gateway holds one such frame at
a time, and a second sender is answered ``too_large``.

An ordinary frame, an event or a reply or a short message, touches neither. A claim is given back
when the device's queue lets the frame go. The arithmetic against ``docker-compose.yml``'s
``mem_limit: 2g``:

====================================================================  ========
Interpreter, FastAPI, httpx, the SQLite stores and live connections    ~80 MiB
The one frame the budget admits, live when it is queued                128 MiB
Replay buffers at their stated worst case (`hub.MAX_REPLAY_BUFFERS`)    64 MiB
A second frame read and parsed before the budget refuses it            128 MiB
The ``websockets`` reassembly of that second frame                      64 MiB
Pieces of files on their way to devices, all of them                   256 MiB
Pieces being read from a hundred apps at once, 2 MiB each              200 MiB
Requests that wait while a device updates (`update_hold.py`, A86)       64 MiB
====================================================================  ========

which totals 984 MiB, under half of what the container is given. Past a bound the answer is a
refusal the app gets over, not an OOM kill that takes every device link and every in-flight request
with it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from .frames import WS_MAX_MESSAGE_BYTES

#: Below this a frame is not worth accounting: replies and events are capped at 64 KiB (§4), so
#: only a message carrying attachments can reach it.
LARGE_FRAME_BYTES = 1024 * 1024
#: One maximal frame. See the arithmetic above.
MAX_INFLIGHT_BYTES = WS_MAX_MESSAGE_BYTES
#: Pieces on their way to one device: twelve full ones, which is more than an app has out at once.
DEVICE_PIECE_BYTES = 8 * 1024 * 1024
#: Pieces on their way to all devices together.
GATEWAY_PIECE_BYTES = 256 * 1024 * 1024
#: Requests that wait for devices to update, those of one account. Nobody fills the room of all.
ACCOUNT_HELD_BYTES = 8 * 1024 * 1024
#: Requests that wait for devices to update, all of them.
HELD_BYTES = 64 * 1024 * 1024


class ByteBudget:
    """How many bytes of large frames the gateway is prepared to hold at once."""

    def __init__(
        self,
        capacity: int = MAX_INFLIGHT_BYTES,
        *,
        threshold: int = LARGE_FRAME_BYTES,
    ) -> None:
        self.capacity = capacity
        self.threshold = threshold
        self._held = 0

    @property
    def held(self) -> int:
        return self._held

    def claim(self, size: int) -> bool:
        """Reserve room for one frame. A frame under the threshold is never refused."""
        if size < self.threshold:
            return True
        if self._held + size > self.capacity:
            return False
        self._held += size
        return True

    def release(self, size: int) -> None:
        if size < self.threshold:
            return
        self._held = max(0, self._held - size)


def claim_all(budgets: Sequence[ByteBudget], size: int) -> Callable[[], None] | None:
    """Room for one frame in every budget, as the call that gives it back; None if one has none."""
    taken: list[ByteBudget] = []

    def release() -> None:
        for budget in taken:
            budget.release(size)

    for budget in budgets:
        if not budget.claim(size):
            release()
            return None
        taken.append(budget)
    return release
