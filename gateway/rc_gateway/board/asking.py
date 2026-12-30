"""Asking a device for an account whose plan may end while the device is waited for (A62, A83).

A piece of work asks the policy before it goes to the device, and can then wait for over a minute:
behind other reads of the same device, and for one that updates or reconnects. So what the gateway
holds itself of the policy is asked again when that wait is over, right before the request is sent.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

from .history import Ask, Frame


class AwaitedHost(Protocol):
    async def device_ready(self, device_id: str) -> bool: ...

    async def ask_device(self, device_id: str, request: Frame, timeout: float) -> Frame | None: ...


def while_allowed(host: AwaitedHost, recheck: Callable[[], Awaitable[None]]) -> Ask:
    """The host's ``ask_device``, which sends nothing once ``recheck`` raises its refusal."""

    async def ask(device_id: str, request: Frame, timeout: float) -> Frame | None:
        if not await host.device_ready(device_id):
            return None
        await recheck()
        return await host.ask_device(device_id, request, timeout)

    return ask
