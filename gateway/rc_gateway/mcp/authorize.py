"""The authorization request behind ``/connect`` (A71).

The client and its redirect URI are checked first, and a failure there is shown on the page and
never sent anywhere, since the redirect URI is not yet trusted. Everything after that is reported
to the client at its redirect URI, with ``state`` and ``iss``.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from . import redirects
from .clients import ClientError, Clients
from .codes import AuthCode, Codes
from .grant_store import GrantRecord, GrantStore
from .limits import CONSENT_VERSION, SCOPE
from .tickets import AuthorizeRequest
from .tokens import pkce_value

#: Carried in the ticket and back to the client, so it is bounded like a URI.
MAX_STATE_CHARS = 2048
PARAMETERS = (
    "response_type",
    "client_id",
    "redirect_uri",
    "code_challenge",
    "code_challenge_method",
    "state",
    "scope",
    "resource",
)


@dataclass(frozen=True)
class ErrorRedirect:
    """A refusal the client hears about at its redirect URI."""

    location: str


@dataclass(frozen=True)
class Authorizer:
    clients: Clients
    grants: GrantStore
    codes: Codes
    issuer: str

    @property
    def resource(self) -> str:
        return f"{self.issuer}/mcp"

    async def check(
        self, query: Mapping[str, list[str]], username: str
    ) -> AuthorizeRequest | ErrorRedirect:
        """The request, or where to send the client its error. Raises ``ClientError`` when the
        client or its redirect URI cannot be trusted."""
        values = _single_values(query)
        client = await self.clients.resolve(values.get("client_id"))
        redirect_uri = values.get("redirect_uri", "")
        if not redirects.matches(client.redirect_uris, redirect_uri):
            raise ClientError("redirect_uri is not one the client registered")
        state = values.get("state")
        if state is not None and len(state) > MAX_STATE_CHARS:
            raise ClientError("state is too long")
        refusal = self._refusal(values)
        if refusal is not None:
            error, description = refusal
            return ErrorRedirect(
                self.reply(redirect_uri, state, error=error, description=description)
            )
        return AuthorizeRequest(
            username=username,
            client_id=client.client_id,
            redirect_uri=redirect_uri,
            code_challenge=values["code_challenge"],
            state=state,
            resource=values.get("resource"),
            client_name=client.name,
            client_host=client.shown_host(redirect_uri),
            verified=client.verified,
        )

    def _refusal(self, values: Mapping[str, str]) -> tuple[str, str] | None:
        if values.get("response_type") != "code":
            return "unsupported_response_type", "response_type must be code"
        if values.get("code_challenge_method") != "S256" or not pkce_value(
            values.get("code_challenge")
        ):
            return "invalid_request", "PKCE with S256 is required"
        if values.get("scope", SCOPE) != SCOPE:
            return "invalid_scope", f"the only scope is {SCOPE}"
        if values.get("resource", self.resource) != self.resource:
            return "invalid_target", f"the only resource is {self.resource}"
        return None

    async def allow(self, request: AuthorizeRequest) -> str:
        """Make the grant, replacing the account's earlier one for this client, and send the
        client a code for it."""
        grant = GrantRecord(
            id=str(uuid.uuid4()),
            username=request.username,
            client_id=request.client_id,
            client_name=request.client_name,
            client_host=request.client_host,
            verified=request.verified,
            consent_version=CONSENT_VERSION,
            created_at=int(time.time()),
            last_used_at=None,
        )
        await self.grants.replace(grant)
        code = self.codes.issue(
            AuthCode(
                client_id=request.client_id,
                redirect_uri=request.redirect_uri,
                code_challenge=request.code_challenge,
                username=request.username,
                resource=self.resource,
                grant_id=grant.id,
                family=uuid.uuid4().hex,
            )
        )
        return self.reply(request.redirect_uri, request.state, code=code)

    def deny(self, request: AuthorizeRequest) -> str:
        return self.reply(
            request.redirect_uri,
            request.state,
            error="access_denied",
            description="the person did not allow the connection",
        )

    def reply(
        self,
        redirect_uri: str,
        state: str | None,
        *,
        code: str | None = None,
        error: str | None = None,
        description: str | None = None,
    ) -> str:
        params: dict[str, str] = {}
        if code is not None:
            params["code"] = code
        if error is not None:
            params["error"] = error
        if description is not None:
            params["error_description"] = description
        if state is not None:
            params["state"] = state
        params["iss"] = self.issuer
        return redirects.with_params(redirect_uri, params)


def _single_values(query: Mapping[str, list[str]]) -> dict[str, str]:
    """One value per parameter: a repeated one makes the request invalid (RFC 6749 3.1)."""
    values: dict[str, str] = {}
    for name in PARAMETERS:
        found = query.get(name, [])
        if len(found) > 1:
            raise ClientError(f"{name} is repeated")
        if found:
            values[name] = found[0]
    return values
