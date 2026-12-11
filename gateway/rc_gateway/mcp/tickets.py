"""The connection page's ticket: a signed copy of one authorization request (A71).

``GET /api/connect/request`` hands it to the page once the request checked out, and
``POST /api/connect/decision`` takes it back, so the decision cannot change what was asked. It lives
10 minutes, belongs to the account that loaded the page, and is spent by the first decision. Its key
is derived from the gateway secret for this purpose alone, so it is never a valid session token.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass

from .limits import MAX_USED_TICKETS, TICKET_SECONDS

_PURPOSE = b"sidecode mcp connect ticket"
_TEXT_FIELDS = (
    "username",
    "client_id",
    "redirect_uri",
    "code_challenge",
    "client_name",
    "client_host",
)


@dataclass(frozen=True)
class AuthorizeRequest:
    """An authorization request that passed every check, and the client it is for."""

    username: str
    client_id: str
    redirect_uri: str
    code_challenge: str
    state: str | None
    resource: str | None
    client_name: str
    client_host: str
    verified: bool


class Tickets:
    def __init__(self, secret: str) -> None:
        self._key = hmac.new(secret.encode("utf-8"), _PURPOSE, hashlib.sha256).digest()
        self._spent: OrderedDict[str, float] = OrderedDict()

    def issue(self, request: AuthorizeRequest, *, now: float | None = None) -> str:
        issued = time.time() if now is None else now
        payload = {
            **asdict(request),
            "exp": int(issued) + TICKET_SECONDS,
            "nonce": secrets.token_urlsafe(16),
        }
        body = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        return f"{body}.{self._sign(body)}"

    def redeem(
        self, ticket: object, username: str, *, now: float | None = None
    ) -> AuthorizeRequest | None:
        """The request a ticket carries, once, for the account it was issued to."""
        current = time.time() if now is None else now
        payload = self._verified(ticket)
        if payload is None:
            return None
        request = _request(payload)
        expires, nonce = payload.get("exp"), payload.get("nonce")
        if (
            request is None
            or request.username != username
            or not isinstance(expires, int)
            or expires <= current
            or not isinstance(nonce, str)
            or nonce in self._spent
        ):
            return None
        self._spend(nonce, current)
        return request

    def _verified(self, ticket: object) -> dict[str, object] | None:
        if not isinstance(ticket, str) or not ticket.isascii() or ticket.count(".") != 1:
            return None
        body, signature = ticket.split(".", 1)
        if not hmac.compare_digest(signature, self._sign(body)):
            return None
        try:
            payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        except (ValueError, TypeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _spend(self, nonce: str, now: float) -> None:
        self._spent[nonce] = now + TICKET_SECONDS
        for key, expiry in list(self._spent.items()):
            if expiry > now and len(self._spent) <= MAX_USED_TICKETS:
                break
            del self._spent[key]

    def _sign(self, body: str) -> str:
        return _b64(hmac.new(self._key, body.encode("ascii"), hashlib.sha256).digest())


def _request(payload: dict[str, object]) -> AuthorizeRequest | None:
    """The request a verified payload carries, or None when its shape is not one issued here."""
    texts = [payload.get(name) for name in _TEXT_FIELDS]
    state, resource, verified = (
        payload.get("state"),
        payload.get("resource"),
        payload.get("verified"),
    )
    if (
        not all(isinstance(value, str) for value in texts)
        or not all(value is None or isinstance(value, str) for value in (state, resource))
        or not isinstance(verified, bool)
    ):
        return None
    username, client_id, redirect_uri, challenge, name, host = (str(value) for value in texts)
    return AuthorizeRequest(
        username=username,
        client_id=client_id,
        redirect_uri=redirect_uri,
        code_challenge=challenge,
        state=None if state is None else str(state),
        resource=None if resource is None else str(resource),
        client_name=name,
        client_host=host,
        verified=verified,
    )


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
