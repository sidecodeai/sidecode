"""What the project summaries need of the gateway around them (A74).

Two small interfaces and a clock, so that they can be driven in a test without a gateway: the hub
(the computer, and the account a session belongs to) and the session index (what a session last
said of itself, and how far it has gone).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from ..board.context import SessionLookup
from ..index import IndexedSession

Frame = dict[str, Any]
Sleep = Callable[[float], Awaitable[None]]


class SummaryHost(Protocol):
    async def ask_device(self, device_id: str, request: Frame, timeout: float) -> Frame | None: ...

    async def session_account(self, session_id: str) -> tuple[str, str] | None: ...

    def device_online(self, device_id: str) -> bool: ...

    #: Told of every session that changed, and of every one that left, on a computer's read loop.
    session_listeners: list[Callable[[IndexedSession], None]]
    session_drop_listeners: list[Callable[[str], None]]


@dataclass(frozen=True)
class Around:
    host: SummaryHost
    sessions: SessionLookup
    clock: Callable[[], float]
    sleep: Sleep

    def now_ms(self) -> int:
        return int(self.clock() * 1000)
