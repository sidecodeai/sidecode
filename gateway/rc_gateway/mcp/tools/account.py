"""One account's computers and sessions for one tool call (A71).

Every id a client names is resolved under the grant's account first: another account's computer,
session or request reads exactly like one that does not exist. Requests then go through the hub as
the account's own app would send them, which checks ownership and access again.
"""

from __future__ import annotations

import asyncio
from typing import Any

from ...devices import DeviceRecord
from ...frames import (
    ERROR_DEVICE_OFFLINE,
    ERROR_NOT_FOUND,
    ERROR_TIMEOUT,
    ERROR_TOO_LARGE,
    ERROR_UNSUPPORTED,
    error_reply,
)
from ...hub import InternalReply
from ...state import GatewayState
from . import errors
from .errors import ToolFailure
from .text import line

Frame = dict[str, Any]

#: A tool's request to a computer ends within this, so no call outlasts a reverse proxy's default
#: 60 s read timeout (Addendum 4); the hub alone would wait up to 65 s.
REQUEST_SECONDS = 50.0
#: A device's refusal message, kept to one line.
MESSAGE_CHARS = 300


class Account:
    def __init__(self, state: GatewayState, username: str) -> None:
        self.state = state
        self.username = username

    async def computers(self) -> list[DeviceRecord]:
        return await self.state.devices.list_for_user(self.username)

    async def computer(self, computer_id: object) -> DeviceRecord:
        if not isinstance(computer_id, str) or not computer_id:
            raise ToolFailure("computer_id is required.")
        record = await self.state.devices.get(computer_id)
        if record is None or record.username != self.username:
            raise ToolFailure(errors.COMPUTER_NOT_FOUND)
        return record

    async def session(self, session_id: object) -> Frame:
        """The stored summary of one of the account's sessions."""
        if not isinstance(session_id, str) or not session_id:
            raise ToolFailure("session_id is required.")
        owner = await self.state.hub.session_account(session_id)
        indexed = await self.state.index.get(session_id) if owner is not None else None
        if owner is None or owner[1] != self.username or indexed is None:
            raise ToolFailure(errors.SESSION_NOT_FOUND)
        return indexed.summary

    def online(self, computer_id: str) -> bool:
        return self.state.hub.device_online(computer_id)

    async def ask(self, request: Frame, *, seconds: float = REQUEST_SECONDS) -> InternalReply:
        """The reply, as it came, ``ok`` or not; a gateway-made ``timeout`` after ``seconds``."""
        try:
            async with asyncio.timeout(seconds):
                return await self.state.hub.request_as(self.username, request)
        except TimeoutError:
            return InternalReply(
                error_reply("", ERROR_TIMEOUT, "device did not reply in time"), False
            )

    async def request(self, request: Frame, *, not_found: str) -> Frame:
        """The device's ``result``; a refusal ends the tool call with its sentence."""
        answer = await self.ask(request)
        if answer.frame.get("ok") is True:
            result = answer.frame.get("result")
            return result if isinstance(result, dict) else {}
        raise refusal(answer, not_found)


def refusal(answer: InternalReply, not_found: str) -> ToolFailure:
    """What a refused request ends the call with (Addendum 6).

    A fixed sentence for what both sides may say (not found, offline, a timeout, unsupported, a
    payload too large); otherwise the gateway's own refusal as ``SideCode refused: ...``, or the
    computer's own words after a sentence that marks them as untrusted.
    """
    error = answer.frame.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    fixed = {
        ERROR_NOT_FOUND: not_found,
        ERROR_DEVICE_OFFLINE: errors.OFFLINE,
        ERROR_TIMEOUT: errors.TIMEOUT,
        ERROR_UNSUPPORTED: errors.UNSUPPORTED,
        ERROR_TOO_LARGE: errors.BUSY,
    }
    if code in fixed:
        return ToolFailure(fixed[str(code)])
    raw = error.get("message") if isinstance(error, dict) else None
    message = line(raw or code, MESSAGE_CHARS)
    if not message:
        return ToolFailure(errors.FAILED)
    if not answer.from_device:
        return ToolFailure(errors.GATEWAY_PREFIX + message)
    return ToolFailure(errors.UNTRUSTED_LEAD + errors.REFUSED_PREFIX + message, untrusted=message)
