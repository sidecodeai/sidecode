"""``/mcp`` in front of the SDK: method, Origin, token, grant, account, rate and concurrency
(A71).

Only a connector access token gets through, an OAuth one or one a person made for an assistant
that takes a static key (``Authorization: Bearer`` or ``X-API-Key``): a session token or a device
token is no such token, and a connector token is accepted nowhere else. Every request reads the
grant and the account again, so a revoked grant or a disabled account stops at once.
"""

from __future__ import annotations

import time
from collections import Counter

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from ..auth import bearer_token
from ..origins import origin_matches
from ..ratelimit import EvictingLimiter
from ..state import GatewayState
from .context import Caller, current_caller
from .grant_store import GrantRecord
from .limits import (
    MCP_CONCURRENT_PER_GRANT,
    MCP_REQUESTS_PER_GRANT_PER_MINUTE,
    TOUCH_INTERVAL_SECONDS,
)
from .server import McpRuntime
from .tokens import ACCESS_KEY_PREFIX, ACCESS_PREFIX, digest

NO_STORE = {"Cache-Control": "no-store"}


class McpEndpoint:
    def __init__(self, state: GatewayState, runtime: McpRuntime) -> None:
        self._state = state
        self._runtime = runtime
        self._origin = state.config.public_origin
        self._metadata = f"{self._origin}/.well-known/oauth-protected-resource/mcp"
        self.limiter = EvictingLimiter(window=60.0, max_per_key=MCP_REQUESTS_PER_GRANT_PER_MINUTE)
        self._running: Counter[str] = Counter()
        self._touched: dict[str, float] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        refusal = await self._refusal(scope)
        if isinstance(refusal, JSONResponse):
            await refusal(scope, receive, send)
            return
        caller = refusal
        if self._running[caller.grant_id] >= MCP_CONCURRENT_PER_GRANT:
            await _too_many()(scope, receive, send)
            return
        self._running[caller.grant_id] += 1
        bound = current_caller.set(caller)
        try:
            await self._runtime.handle(scope, receive, send)
        finally:
            current_caller.reset(bound)
            self._running[caller.grant_id] -= 1
            if self._running[caller.grant_id] <= 0:
                del self._running[caller.grant_id]

    async def _refusal(self, scope: Scope) -> Caller | JSONResponse:
        """The caller, or the answer that turns the request away before the MCP server sees it.

        POST only (Addendum 5): the SDK would hold a GET open as a stream that never ends.
        """
        if scope.get("method") != "POST":
            response = _json({"error": "method_not_allowed"}, 405)
            response.headers["Allow"] = "POST"
            return response
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin is not None and not origin_matches(origin, self._origin):
            return _json({"error": "forbidden"}, 403)
        token, kinds = presented(headers)
        caller = await self._caller(token, kinds)
        if caller is None:
            # Always the challenge, never a limit (Addendum 6): a discovery probe or an expired
            # token from a vendor's shared address must learn where to authorize.
            return self._unauthorized(bool(token))
        if self.limiter.limited(caller.grant_id):
            return _too_many()
        return caller

    async def _caller(self, token: str, kinds: tuple[str, ...]) -> Caller | None:
        if not token.startswith(kinds):
            return None
        grant = await self._state.grants.by_access(digest(token))
        if grant is None:
            return None
        account = await self._state.users.get(grant.username)
        if account is None or not account.active:
            return None
        await self._touch(grant)
        return Caller(grant.id, grant.username, grant.consent_version)

    async def _touch(self, grant: GrantRecord) -> None:
        now = time.monotonic()
        if now - self._touched.get(grant.id, -TOUCH_INTERVAL_SECONDS) < TOUCH_INTERVAL_SECONDS:
            return
        if len(self._touched) > 4096:
            self._touched.clear()
        self._touched[grant.id] = now
        await self._state.grants.touch(grant.id)

    def _unauthorized(self, had_token: bool) -> JSONResponse:
        challenge = f'Bearer resource_metadata="{self._metadata}"'
        if had_token:
            challenge += ', error="invalid_token"'
        response = _json({"error": "invalid_token" if had_token else "unauthorized"}, 401)
        response.headers["WWW-Authenticate"] = challenge
        return response


def presented(headers: Headers) -> tuple[str, tuple[str, ...]]:
    """The credential a request carries and the kinds it may be: a bearer token of either kind, or
    in ``X-API-Key`` only a person's access token, for an assistant that sends its key there
    (Addendum 2)."""
    bearer = bearer_token(headers.get("authorization"))
    if bearer:
        return bearer, (ACCESS_PREFIX, ACCESS_KEY_PREFIX)
    return headers.get("x-api-key", "").strip(), (ACCESS_KEY_PREFIX,)


def _too_many() -> JSONResponse:
    response = _json({"error": "too_many_requests"}, 429)
    response.headers["Retry-After"] = "60"
    return response


def _json(body: dict[str, str], status: int) -> JSONResponse:
    return JSONResponse(body, status_code=status, headers=NO_STORE)
