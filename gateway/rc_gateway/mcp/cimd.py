"""Client ID Metadata Documents: a ``client_id`` that is the https URL of the client's own
description (A71).

The gateway fetches the document only from public addresses, over https, within 5 s, at most
16 KiB and without following redirects, and keeps what it read for 24 h and a failure for 60 s.
Its ``logo_uri`` is never fetched or shown.
"""

from __future__ import annotations

import asyncio
import json
import ssl
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpcore

from . import addresses, pinned, redirects
from .limits import (
    CIMD_CACHE_ENTRIES,
    CIMD_CACHE_SECONDS,
    CIMD_FAILURE_CACHE_SECONDS,
    CIMD_MAX_BYTES,
    CIMD_TIMEOUT_SECONDS,
    MAX_URI_CHARS,
)
from .names import display_name

#: Fetch a URL from one checked address: the status and the body. Replaced in tests.
Fetcher = Callable[[str, str], Awaitable[tuple[int, bytes]]]
_FAILURES = (
    httpcore.NetworkError,
    httpcore.ProtocolError,
    httpcore.TimeoutException,
    httpcore.UnsupportedProtocol,
    OSError,
    ssl.SSLError,
    TimeoutError,
    ValueError,
    UnicodeError,
)


class MetadataError(ValueError):
    """The client_id's document could not be used; the message says why, for the page."""


@dataclass(frozen=True)
class ClientMetadata:
    client_id: str
    name: str
    host: str
    redirect_uris: tuple[str, ...]


def metadata_url(value: str) -> bool:
    """Whether ``value`` may be fetched as a client_id: https with a path, no fragment, no
    userinfo, no dot segments, the default port."""
    if (
        len(value) > MAX_URI_CHARS
        or not value.isascii()
        or any(char.isspace() or ord(char) < 32 for char in value)
    ):
        return False
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return False
    segments = parts.path.split("/")
    return (
        parts.scheme == "https"
        and bool(parts.hostname)
        and parts.username is None
        and port in (None, 443)
        and "#" not in value
        and parts.path not in ("", "/")
        and "." not in segments
        and ".." not in segments
    )


class MetadataDocuments:
    def __init__(
        self,
        *,
        resolver: addresses.Resolver = addresses.resolve,
        fetcher: Fetcher | None = None,
    ) -> None:
        self._resolve = resolver
        self._fetch: Fetcher = fetcher if fetcher is not None else _fetch
        #: What a client_id read as: its metadata for 24 h, or why it failed for 60 s, so a
        #: page reloaded against an unreachable host does not fetch it again and again.
        self._cache: OrderedDict[str, tuple[float, ClientMetadata | MetadataError]] = OrderedDict()

    async def get(self, client_id: str) -> ClientMetadata:
        cached = self._cache.get(client_id)
        if cached is not None and cached[0] > time.monotonic():
            self._cache.move_to_end(client_id)
            found = cached[1]
        else:
            found = await self._read(client_id)
        if isinstance(found, MetadataError):
            raise MetadataError(str(found))
        return found

    async def _read(self, client_id: str) -> ClientMetadata | MetadataError:
        try:
            found: ClientMetadata | MetadataError = await self._load(client_id)
            lifetime: float = CIMD_CACHE_SECONDS
        except MetadataError as exc:
            found, lifetime = exc, CIMD_FAILURE_CACHE_SECONDS
        self._cache[client_id] = (time.monotonic() + lifetime, found)
        self._cache.move_to_end(client_id)
        while len(self._cache) > CIMD_CACHE_ENTRIES:
            self._cache.popitem(last=False)
        return found

    async def _load(self, client_id: str) -> ClientMetadata:
        if not metadata_url(client_id):
            raise MetadataError("client_id is not a usable https URL")
        host = urlsplit(client_id).hostname or ""
        try:
            async with asyncio.timeout(CIMD_TIMEOUT_SECONDS):
                address = await self._public_address(host)
                status, body = await self._fetch(client_id, address)
        except MetadataError:
            raise
        except _FAILURES as exc:
            raise MetadataError("the client's metadata document could not be fetched") from exc
        if status != 200:
            raise MetadataError("the client's metadata document could not be fetched")
        return parse(client_id, host, body)

    async def _public_address(self, host: str) -> str:
        found = await self._resolve(host)
        if not found or not all(addresses.public(item) for item in found):
            raise MetadataError("the client's metadata document is not on a public address")
        return found[0]


async def _fetch(url: str, address: str) -> tuple[int, bytes]:
    return await pinned.get(url, address, max_bytes=CIMD_MAX_BYTES)


def parse(client_id: str, host: str, body: bytes) -> ClientMetadata:
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise MetadataError("the client's metadata document is not JSON") from exc
    if not isinstance(data, dict) or data.get("client_id") != client_id:
        raise MetadataError("the client's metadata document names another client_id")
    uris = redirects.usable(data.get("redirect_uris"))
    if not uris:
        raise MetadataError("the client's metadata document has no usable redirect_uris")
    if data.get("token_endpoint_auth_method", "none") != "none":
        raise MetadataError("only public clients are supported")
    name = display_name(data.get("client_name"), fallback=host)
    return ClientMetadata(client_id=client_id, name=name, host=host, redirect_uris=uris)
