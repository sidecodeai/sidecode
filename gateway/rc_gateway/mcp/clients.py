"""Who a ``client_id`` is: a metadata document's URL, or an id this gateway signed (A71).

A client that publishes its own document is shown as verified, under the host of its URL. One that
registered itself is shown as unverified, under the host of the redirect URI in use, because anyone
can register any name.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from . import redirects
from .cimd import MetadataDocuments, MetadataError
from .client_ids import MAX_CLIENT_ID_CHARS, ClientIds, RegisteredClient
from .names import display_name
from .tokens import CLIENT_PREFIX

GRANT_TYPES = ("authorization_code", "refresh_token")


class ClientError(ValueError):
    """An unknown or unusable client; the message is the ``error_description``."""


class RegistrationError(ValueError):
    def __init__(self, error: str, description: str) -> None:
        super().__init__(description)
        self.error = error


@dataclass(frozen=True)
class ClientInfo:
    client_id: str
    name: str
    #: The client_id URL's host for a verified client; empty for a registered one.
    host: str
    verified: bool
    redirect_uris: tuple[str, ...]

    def shown_host(self, redirect_uri: str) -> str:
        """The host a person is shown: a registered client's is that of the redirect URI in use,
        where the code will go, not of whichever URI it listed first (Addendum 5)."""
        return self.host if self.verified else redirects.host_of(redirect_uri)


class Clients:
    def __init__(self, ids: ClientIds, documents: MetadataDocuments) -> None:
        self.ids = ids
        self.documents = documents

    async def resolve(self, client_id: object) -> ClientInfo:
        if not isinstance(client_id, str) or not client_id:
            raise ClientError("client_id is required")
        if client_id.startswith("https://"):
            try:
                metadata = await self.documents.get(client_id)
            except MetadataError as exc:
                raise ClientError(str(exc)) from exc
            return ClientInfo(client_id, metadata.name, metadata.host, True, metadata.redirect_uris)
        registered = self.ids.read(client_id) if client_id.startswith(CLIENT_PREFIX) else None
        if registered is None:
            raise ClientError("unknown client_id")
        return ClientInfo(
            registered.client_id, registered.client_name, "", False, registered.redirect_uris
        )

    def register(self, body: dict[str, Any]) -> RegisteredClient:
        """RFC 7591 for a public client. Raises ``RegistrationError`` for metadata it refuses."""
        uris = redirects.usable(body.get("redirect_uris"))
        if not uris:
            raise RegistrationError(
                "invalid_redirect_uri", "redirect_uris needs an https or loopback http URI"
            )
        _require_public(body)
        name = display_name(body.get("client_name"), fallback=redirects.host_of(uris[0]))
        issued_at = int(time.time())
        client_id = self.ids.issue(uris, name, issued_at)
        if len(client_id) > MAX_CLIENT_ID_CHARS:
            raise RegistrationError("invalid_client_metadata", "the client metadata is too long")
        return RegisteredClient(client_id, name, uris, issued_at)


def registration_view(client: RegisteredClient) -> dict[str, Any]:
    return {
        "client_id": client.client_id,
        "client_id_issued_at": client.issued_at,
        "client_name": client.client_name,
        "redirect_uris": list(client.redirect_uris),
        "grant_types": list(GRANT_TYPES),
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }


def _require_public(body: dict[str, Any]) -> None:
    if body.get("token_endpoint_auth_method", "none") != "none":
        raise RegistrationError("invalid_client_metadata", "only public clients are supported")
    if not _subset(body.get("grant_types", list(GRANT_TYPES)), GRANT_TYPES):
        raise RegistrationError("invalid_client_metadata", "unsupported grant_types")
    if not _subset(body.get("response_types", ["code"]), ("code",)):
        raise RegistrationError("invalid_client_metadata", "unsupported response_types")


def _subset(value: object, allowed: tuple[str, ...]) -> bool:
    return isinstance(value, list) and all(item in allowed for item in value)
