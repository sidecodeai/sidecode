"""Which addresses the gateway may fetch a client's metadata from: public ones only (A71)."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
#: Resolve a host name to the addresses it has; replaced in tests, which touch no network.
Resolver = Callable[[str], Awaitable[list[str]]]


def public(value: str) -> bool:
    """False for loopback, private, link-local, CGNAT, multicast, reserved and unique-local
    addresses, and for any IPv6 address that carries one of those as its IPv4 address."""
    try:
        address: IPAddress = ipaddress.ip_address(value)
    except ValueError:
        return False
    return all(_global(item) for item in _views(address))


def _views(address: IPAddress) -> list[IPAddress]:
    views: list[IPAddress] = [address]
    if isinstance(address, ipaddress.IPv6Address):
        for embedded in (address.ipv4_mapped, address.sixtofour):
            if embedded is not None:
                views.append(embedded)
        if address.teredo is not None:
            views.extend(address.teredo)
    return views


def _global(address: IPAddress) -> bool:
    return address.is_global and not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


async def resolve(host: str) -> list[str]:
    """Every address ``host`` resolves to, literal addresses included."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    found: list[str] = []
    for info in infos:
        address = str(info[4][0])
        if address not in found:
            found.append(address)
    return found
