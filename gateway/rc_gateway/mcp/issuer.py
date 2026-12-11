"""The token endpoint's work: codes for tokens, refresh with rotation, revocation (A71)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..users import UserStore
from .codes import Codes
from .grant_store import GrantStore, RotateOutcome, TokenPair
from .limits import ACCESS_TOKEN_SECONDS, SCOPE
from .tokens import (
    ACCESS_PREFIX,
    REFRESH_PREFIX,
    digest,
    new_secret,
    pkce_value,
    s256_matches,
)


class TokenError(Exception):
    """An RFC 6749 error, answered with 400."""

    def __init__(self, error: str, description: str) -> None:
        super().__init__(description)
        self.error = error
        self.description = description


@dataclass(frozen=True)
class Issuer:
    grants: GrantStore
    codes: Codes
    users: UserStore
    resource: str

    async def subject(self, form: Mapping[str, str]) -> str | None:
        """The grant a token request is counted against: the one behind a live code or a known
        refresh token. None counts it against the caller's address (Addendum 3)."""
        grant_type = form.get("grant_type")
        if grant_type == "authorization_code":
            code = self.codes.peek(form.get("code", ""))
            return None if code is None else code.grant_id
        presented = form.get("refresh_token", "")
        if grant_type == "refresh_token" and presented.startswith(REFRESH_PREFIX):
            return await self.grants.refresh_grant(digest(presented))
        return None

    async def exchange(self, form: Mapping[str, str]) -> dict[str, Any]:
        client_id = _required(form, "client_id")
        code, reused = self.codes.take(_required(form, "code"))
        if code is None:
            raise TokenError("invalid_grant", "the code is invalid or expired")
        if reused:
            await self.grants.revoke_family(code.family)
            raise TokenError("invalid_grant", "the code was already used")
        if code.client_id != client_id or form.get("redirect_uri") != code.redirect_uri:
            raise TokenError("invalid_grant", "the code was issued to another client or URI")
        verifier = form.get("code_verifier", "")
        if not pkce_value(verifier) or not s256_matches(verifier, code.code_challenge):
            raise TokenError("invalid_grant", "the code_verifier does not match")
        self._check_resource(form)
        await self._require_live(code.username)
        access, refresh = new_secret(ACCESS_PREFIX), new_secret(REFRESH_PREFIX)
        if not await self.grants.issue(
            code.grant_id, TokenPair(digest(access), digest(refresh), code.family)
        ):
            raise TokenError("invalid_grant", "the connection no longer exists")
        return _tokens(access, refresh)

    async def refresh(self, form: Mapping[str, str]) -> dict[str, Any]:
        client_id = _required(form, "client_id")
        presented = _required(form, "refresh_token")
        self._check_resource(form)
        access, refresh = new_secret(ACCESS_PREFIX), new_secret(REFRESH_PREFIX)
        outcome, grant = await self.grants.rotate(
            digest(presented), client_id, TokenPair(digest(access), digest(refresh), "")
        )
        if outcome is RotateOutcome.REUSED:
            raise TokenError("invalid_grant", "the refresh token was already used")
        if outcome is not RotateOutcome.ROTATED or grant is None:
            raise TokenError("invalid_grant", "the refresh token is invalid or expired")
        await self._require_live(grant.username)
        return _tokens(access, refresh)

    async def revoke(self, form: Mapping[str, str]) -> None:
        token, client_id = form.get("token", ""), form.get("client_id", "")
        if token.startswith((ACCESS_PREFIX, REFRESH_PREFIX)) and client_id:
            await self.grants.revoke_token(digest(token), client_id)

    def _check_resource(self, form: Mapping[str, str]) -> None:
        if form.get("resource", self.resource) != self.resource:
            raise TokenError("invalid_target", f"the only resource is {self.resource}")

    async def _require_live(self, username: str) -> None:
        account = await self.users.get(username)
        if account is None or not account.active:
            raise TokenError("invalid_grant", "the account is not active")


def _required(form: Mapping[str, str], name: str) -> str:
    value = form.get(name, "")
    if not value:
        raise TokenError("invalid_request", f"{name} is required")
    return value


def _tokens(access: str, refresh: str) -> dict[str, Any]:
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_SECONDS,
        "refresh_token": refresh,
        "scope": SCOPE,
    }
