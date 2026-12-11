"""One HTTPS GET to an address the caller already checked (A71).

The URL's host still names the server for TLS (SNI and certificate checks), but the connection goes
to ``address`` and nowhere else, so a second DNS answer cannot move it onto a private network. No
redirect is followed, nothing is retried, and the body is read up to a bound.
"""

from __future__ import annotations

import ssl
from collections.abc import Iterable

import httpcore

ACCEPT_JSON = [(b"Accept", b"application/json"), (b"User-Agent", b"SideCode-Gateway")]


class TooLarge(ValueError):
    """The body is longer than the caller allows."""


class PinnedBackend(httpcore.AsyncNetworkBackend):
    """Connects every request to one address, whatever host the URL names."""

    def __init__(self, address: str, inner: httpcore.AsyncNetworkBackend) -> None:
        self._address = address
        self._inner = inner

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        return await self._inner.connect_tcp(
            self._address, port, timeout, local_address, socket_options
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        raise httpcore.ConnectError("unix sockets are never used")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


async def get(
    url: str,
    address: str,
    *,
    max_bytes: int,
    backend: httpcore.AsyncNetworkBackend | None = None,
) -> tuple[int, bytes]:
    """The status and body of ``GET url`` from ``address``. Raises ``TooLarge`` past
    ``max_bytes``, and httpcore's or the socket's errors when the exchange fails."""
    network = PinnedBackend(address, backend if backend is not None else httpcore.AnyIOBackend())
    async with (
        httpcore.AsyncConnectionPool(
            ssl_context=ssl.create_default_context(),
            network_backend=network,
            max_connections=1,
            retries=0,
        ) as pool,
        pool.stream("GET", url, headers=ACCEPT_JSON) as response,
    ):
        body = bytearray()
        async for chunk in response.aiter_stream():
            body.extend(chunk)
            if len(body) > max_bytes:
                raise TooLarge(f"more than {max_bytes} bytes")
        return response.status, bytes(body)
