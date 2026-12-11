"""Everything the connector holds for one gateway process (A71)."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable

from fastapi import Request

from ..logging import logger
from ..ratelimit import EvictingLimiter, address_bucket
from ..state import GatewayState
from ..users import UserRecord
from .authorize import Authorizer
from .cimd import MetadataDocuments
from .client_ids import ClientIds
from .clients import Clients
from .codes import Codes
from .endpoint import McpEndpoint
from .issuer import Issuer
from .limits import (
    CONNECT_DECISIONS_PER_ACCOUNT_PER_MINUTE,
    CONNECT_REQUESTS_PER_ACCOUNT_PER_MINUTE,
    PRUNE_INTERVAL_SECONDS,
    REGISTRATIONS_PER_ADDRESS_PER_HOUR,
    REVOCATIONS_PER_ADDRESS_PER_MINUTE,
    TOKEN_REQUESTS_PER_ADDRESS_PER_MINUTE,
    TOKEN_REQUESTS_PER_GRANT_PER_MINUTE,
)
from .server import McpRuntime, build_server
from .tickets import Tickets
from .tools.dispatch import ToolBox
from .tools.waits import SessionWaits

log = logger("rc_gateway.mcp")

#: The account as the connection page names it: the username, unless the gateway passes a label
#: of its own to ``mount_mcp``.
AccountLabel = Callable[[UserRecord], Awaitable[str]]


async def username_label(account: UserRecord) -> str:
    return account.username


class McpConnector:
    def __init__(
        self,
        state: GatewayState,
        *,
        account_label: AccountLabel = username_label,
        documents: MetadataDocuments | None = None,
    ) -> None:
        origin = state.config.public_origin
        self.state = state
        self.account_label = account_label
        self.clients = Clients(
            ClientIds(state.config.secret),
            documents if documents is not None else MetadataDocuments(),
        )
        codes = Codes()
        self.tickets = Tickets(state.config.secret)
        self.authorizer = Authorizer(self.clients, state.grants, codes, origin)
        self.issuer = Issuer(state.grants, codes, state.users, f"{origin}/mcp")
        # Addendum 3: a token request is counted against its grant when it names a live code or a
        # known refresh token, and against the caller's address otherwise. Addendum 5: a full table
        # forgets its stalest key rather than refusing a new one, and an IPv6 address counts by
        # its /64.
        self.registration_limiter = _per_address(REGISTRATIONS_PER_ADDRESS_PER_HOUR, 3600.0)
        self.grant_token_limiter = EvictingLimiter(
            window=60.0, max_per_key=TOKEN_REQUESTS_PER_GRANT_PER_MINUTE
        )
        self.address_token_limiter = _per_address(TOKEN_REQUESTS_PER_ADDRESS_PER_MINUTE)
        self.revocation_limiter = _per_address(REVOCATIONS_PER_ADDRESS_PER_MINUTE)
        self.request_limiter = EvictingLimiter(
            window=60.0, max_per_key=CONNECT_REQUESTS_PER_ACCOUNT_PER_MINUTE
        )
        self.decision_limiter = EvictingLimiter(
            window=60.0, max_per_key=CONNECT_DECISIONS_PER_ACCOUNT_PER_MINUTE
        )
        self.waits = SessionWaits()
        self.runtime = McpRuntime(build_server(ToolBox(state, self.waits)), origin)
        self.endpoint = McpEndpoint(state, self.runtime)
        self._pruner: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self.state.hub.session_listeners.append(self.waits.on_session)
        await self.prune()
        await self.runtime.start()
        self._pruner = asyncio.create_task(self._prune_hourly())

    async def stop(self) -> None:
        if self._pruner is not None:
            self._pruner.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pruner
            self._pruner = None
        await self.runtime.stop()
        with contextlib.suppress(ValueError):
            self.state.hub.session_listeners.remove(self.waits.on_session)

    async def prune(self) -> None:
        """Drop grants unused for 90 days, expired access tokens and every expired token row."""
        grants = await self.state.grants.prune()
        if grants:
            log.info("pruned idle connections", grants=grants)

    async def _prune_hourly(self) -> None:
        while True:
            await asyncio.sleep(PRUNE_INTERVAL_SECONDS)
            try:
                await self.prune()
            except Exception:
                log.exception("pruning connected apps failed")


def _per_address(per_window: int, window: float = 60.0) -> EvictingLimiter:
    return EvictingLimiter(window=window, max_per_key=per_window, key=address_bucket)


def connector_of(request: Request) -> McpConnector:
    connector: McpConnector = request.app.state.mcp
    return connector
