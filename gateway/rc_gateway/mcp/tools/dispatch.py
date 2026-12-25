"""Running one tool call for the grant the request carries, and logging it (A71).

The log line names the tool, the grant, the account, the outcome and how long it took; never an
argument or a result.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

import mcp_types as types

from ...logging import logger
from ...state import GatewayState
from ...summaries.service import SummaryService
from ..context import Caller, current_caller
from . import actions, errors, projects, reads, results
from .account import Account
from .errors import ToolFailure
from .specs import PROJECT_SUMMARY, TOOLS
from .waits import SessionWaits, wait_for_session

log = logger("rc_gateway.mcp.tools")

Frame = dict[str, Any]
Handler = Callable[[Account, Caller, Frame], Awaitable[Frame]]


class ToolBox:
    def __init__(self, state: GatewayState, waits: SessionWaits) -> None:
        self._state = state
        self._handlers: dict[str, Handler] = {
            "list_computers": _reader(reads.list_computers),
            "list_sessions": _reader(reads.list_sessions),
            "get_session": _reader(reads.get_session),
            "list_folders": _reader(reads.list_folders),
            "start_session": actions.start_session,
            "send_message": actions.send_message,
            "answer_question": actions.answer_question,
            "respond_to_approval": actions.respond_to_approval,
            "stop_session": actions.stop_session,
            "wait_for_session": _waiter(waits),
        }
        #: What a client is offered: the project summary only where the gateway makes one (A74).
        self.specs: tuple[types.Tool, ...] = TOOLS
        if state.summaries is not None:
            self.specs = (*TOOLS, PROJECT_SUMMARY)
            self._handlers[PROJECT_SUMMARY.name] = _summarizer(state.summaries)

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self._handlers)

    async def call(self, name: str, arguments: Frame | None) -> types.CallToolResult:
        caller = current_caller.get()
        handler = self._handlers.get(name)
        if caller is None or handler is None:
            return results.failure(f"Unknown tool: {name[:64]}." if caller else errors.FAILED)
        started = time.monotonic()
        outcome = "error"
        try:
            payload = await handler(Account(self._state, caller.username), caller, arguments or {})
            outcome = "ok"
            return results.success(payload)
        except ToolFailure as exc:
            outcome = "refused"
            return results.failure(str(exc), untrusted=exc.untrusted)
        except Exception as exc:
            log.warning(
                "mcp tool failed", tool=name, grant=caller.grant_id, error=type(exc).__name__
            )
            return results.failure(errors.FAILED)
        finally:
            log.info(
                "mcp tool",
                tool=name,
                grant=caller.grant_id,
                username=caller.username,
                outcome=outcome,
                duration_ms=int((time.monotonic() - started) * 1000),
            )


def _reader(read: Callable[[Account, Frame], Awaitable[Frame]]) -> Handler:
    async def handler(account: Account, caller: Caller, args: Frame) -> Frame:
        return await read(account, args)

    return handler


def _waiter(waits: SessionWaits) -> Handler:
    async def handler(account: Account, caller: Caller, args: Frame) -> Frame:
        return await wait_for_session(account, waits, args)

    return handler


def _summarizer(summaries: SummaryService) -> Handler:
    async def handler(account: Account, caller: Caller, args: Frame) -> Frame:
        return await projects.get_project_summary(account, summaries, args)

    return handler
