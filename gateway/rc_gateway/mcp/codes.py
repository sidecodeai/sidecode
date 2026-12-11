"""Authorization codes: in memory, 60 seconds, single use (A71).

A code is bound to the client, the redirect URI, the PKCE challenge, the account, the resource and
the grant the decision made. Presented a second time it is refused, and the caller revokes every
token issued from it, which is the family the code names.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from .limits import CODE_SECONDS, MAX_PENDING_CODES
from .tokens import CODE_PREFIX, digest, new_secret


@dataclass(frozen=True)
class AuthCode:
    client_id: str
    redirect_uri: str
    code_challenge: str
    username: str
    resource: str
    grant_id: str
    family: str


@dataclass
class _Entry:
    code: AuthCode
    expires_at: float
    used: bool = False


class Codes:
    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}

    def issue(self, code: AuthCode, *, now: float | None = None) -> str:
        current = time.time() if now is None else now
        self._expire(current)
        while len(self._entries) >= MAX_PENDING_CODES:
            del self._entries[next(iter(self._entries))]
        value = new_secret(CODE_PREFIX)
        self._entries[digest(value)] = _Entry(code, current + CODE_SECONDS)
        return value

    def take(self, value: str, *, now: float | None = None) -> tuple[AuthCode | None, bool]:
        """The code and whether it had already been used; ``(None, False)`` when it is unknown or
        expired. Taking a code uses it."""
        self._expire(time.time() if now is None else now)
        entry = self._entries.get(digest(value))
        if entry is None:
            return None, False
        reused = entry.used
        entry.used = True
        return entry.code, reused

    def peek(self, value: str, *, now: float | None = None) -> AuthCode | None:
        """A live code not yet used, without using it: what a token request is counted against."""
        self._expire(time.time() if now is None else now)
        entry = self._entries.get(digest(value))
        return None if entry is None or entry.used else entry.code

    def _expire(self, now: float) -> None:
        for key in [key for key, entry in self._entries.items() if entry.expires_at <= now]:
            del self._entries[key]
