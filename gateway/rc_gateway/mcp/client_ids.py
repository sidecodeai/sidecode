"""Dynamic Client Registration with nothing stored (RFC 7591, A71 Addendum 3).

A registered client's id carries its own metadata: ``scd_`` + base64url of the canonical JSON of
its usable redirect URIs, its name and when it was issued, then ``.`` and an HMAC-SHA256 of that
under a key derived from the gateway secret for this purpose alone. Registering writes nothing, so
a flood of registrations costs no storage, and an id is honoured for as long as the secret is.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass

from .tokens import CLIENT_PREFIX

#: A client_id over this is refused at registration and never read.
MAX_CLIENT_ID_CHARS = 2048
_PURPOSE = b"sidecode mcp client id"


@dataclass(frozen=True)
class RegisteredClient:
    client_id: str
    client_name: str
    redirect_uris: tuple[str, ...]
    issued_at: int


class ClientIds:
    def __init__(self, secret: str) -> None:
        self._key = hmac.new(secret.encode("utf-8"), _PURPOSE, hashlib.sha256).digest()

    def issue(self, redirect_uris: tuple[str, ...], name: str, issued_at: int) -> str:
        document = {
            "client_name": name,
            "issued_at": issued_at,
            "redirect_uris": list(redirect_uris),
        }
        canonical = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        body = _b64(canonical.encode("ascii"))
        return f"{CLIENT_PREFIX}{body}.{self._sign(body)}"

    def read(self, client_id: str) -> RegisteredClient | None:
        """The registration an id carries, or None for one this gateway did not sign."""
        if (
            len(client_id) > MAX_CLIENT_ID_CHARS
            or not client_id.isascii()
            or not client_id.startswith(CLIENT_PREFIX)
        ):
            return None
        signed = client_id.removeprefix(CLIENT_PREFIX)
        if signed.count(".") != 1:
            return None
        body, signature = signed.split(".", 1)
        if not hmac.compare_digest(signature, self._sign(body)):
            return None
        try:
            document = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
            return RegisteredClient(
                client_id=client_id,
                client_name=str(document["client_name"]),
                redirect_uris=tuple(str(uri) for uri in document["redirect_uris"]),
                issued_at=int(document["issued_at"]),
            )
        except (ValueError, TypeError, KeyError):
            return None

    def _sign(self, body: str) -> str:
        return _b64(hmac.new(self._key, body.encode("ascii"), hashlib.sha256).digest())


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
