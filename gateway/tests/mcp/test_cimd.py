"""A71: client ID metadata documents, fetched only from public addresses, with no network here."""

from __future__ import annotations

import json
from typing import Any

import httpcore
import pytest

from rc_gateway.mcp import pinned
from rc_gateway.mcp.addresses import public
from rc_gateway.mcp.cimd import MetadataDocuments, MetadataError, metadata_url

from .oauth import CLIENT_ID, PUBLIC_ADDRESS, REDIRECT, FakeMetadataHost


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "224.0.0.1",
        "240.0.0.1",
        "0.0.0.0",
        "::1",
        "fd00::1",
        "fe80::1",
        "::ffff:10.0.0.1",
        "2002:0a00:0001::1",
        "not an address",
    ],
)
def test_private_and_special_addresses_are_refused(address: str) -> None:
    assert not public(address)


@pytest.mark.parametrize("address", ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"])
def test_public_addresses_are_allowed(address: str) -> None:
    assert public(address)


@pytest.mark.parametrize(
    "url",
    [
        "http://client.example.com/c.json",
        "https://client.example.com",
        "https://client.example.com/",
        "https://client.example.com:8443/c.json",
        "https://user@client.example.com/c.json",
        "https://client.example.com/c.json#frag",
        "https://client.example.com/a/../c.json",
        "https://client.example.com/a/./c.json",
        "https://client.example.com/c json",
    ],
)
def test_a_client_id_url_must_be_plain_https_with_a_path(url: str) -> None:
    assert not metadata_url(url)


def test_a_good_client_id_url() -> None:
    assert metadata_url(CLIENT_ID)
    assert metadata_url("https://client.example.com:443/c.json")


async def test_the_document_is_fetched_from_the_checked_address_and_cached() -> None:
    host = FakeMetadataHost()
    documents = host.documents_store()
    first = await documents.get(CLIENT_ID)
    second = await documents.get(CLIENT_ID)
    assert first == second
    assert host.fetched == [(CLIENT_ID, PUBLIC_ADDRESS)]
    assert first.host == "client.example.com"
    assert first.name == "Example App"
    assert first.redirect_uris == (REDIRECT, "http://127.0.0.1/callback")


@pytest.mark.parametrize("addresses", [["10.0.0.5"], [PUBLIC_ADDRESS, "127.0.0.1"], []])
async def test_a_host_with_any_private_address_is_never_fetched(addresses: list[str]) -> None:
    host = FakeMetadataHost()
    host.addresses["client.example.com"] = addresses
    with pytest.raises(MetadataError):
        await host.documents_store().get(CLIENT_ID)
    assert host.fetched == []


@pytest.mark.parametrize(
    "change",
    [
        {"client_id": "https://other.example.com/c.json"},
        {"redirect_uris": []},
        {"redirect_uris": ["http://evil.example.com/cb"]},
        {"token_endpoint_auth_method": "client_secret_basic"},
    ],
)
async def test_an_unusable_document_is_refused(change: dict[str, Any]) -> None:
    host = FakeMetadataHost()
    host.documents[CLIENT_ID] = {**host.documents[CLIENT_ID], **change}
    with pytest.raises(MetadataError):
        await host.documents_store().get(CLIENT_ID)


@pytest.mark.parametrize("status", [301, 302, 404, 500])
async def test_anything_but_200_is_refused_and_no_redirect_is_followed(status: int) -> None:
    host = FakeMetadataHost()
    host.status = status
    with pytest.raises(MetadataError):
        await host.documents_store().get(CLIENT_ID)
    assert len(host.fetched) == 1


async def test_a_name_longer_than_80_characters_is_cut() -> None:
    host = FakeMetadataHost()
    host.documents[CLIENT_ID] = {**host.documents[CLIENT_ID], "client_name": "n" * 200}
    assert (await host.documents_store().get(CLIENT_ID)).name == "n" * 80


class RecordingBackend(httpcore.AsyncMockBackend):
    def __init__(self, buffer: list[bytes]) -> None:
        super().__init__(buffer)
        self.hosts: list[str] = []

    async def connect_tcp(self, host: str, port: int, *args: Any, **kwargs: Any) -> Any:
        self.hosts.append(host)
        return await super().connect_tcp(host, port, *args, **kwargs)


def _response(body: bytes, status: str = "200 OK", **headers: str) -> list[bytes]:
    head = f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\n"
    head += "".join(f"{name}: {value}\r\n" for name, value in headers.items())
    return [(head + "\r\n").encode("ascii"), body]


async def test_the_real_fetch_connects_to_the_pinned_address_not_the_host() -> None:
    body = json.dumps({"client_id": CLIENT_ID}).encode()
    backend = RecordingBackend(_response(body))
    status, read = await pinned.get(CLIENT_ID, PUBLIC_ADDRESS, max_bytes=16384, backend=backend)
    assert (status, read) == (200, body)
    assert backend.hosts == [PUBLIC_ADDRESS]


async def test_the_real_fetch_stops_past_the_size_bound() -> None:
    backend = RecordingBackend(_response(b"x" * 20000))
    with pytest.raises(pinned.TooLarge):
        await pinned.get(CLIENT_ID, PUBLIC_ADDRESS, max_bytes=16384, backend=backend)


async def test_the_real_fetch_reports_a_redirect_without_following_it() -> None:
    backend = RecordingBackend(_response(b"", "302 Found", Location="https://10.0.0.1/x"))
    status, _ = await pinned.get(CLIENT_ID, PUBLIC_ADDRESS, max_bytes=16384, backend=backend)
    assert status == 302
    assert backend.hosts == [PUBLIC_ADDRESS]


async def test_a_slow_host_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from rc_gateway.mcp import cimd

    async def slow(url: str, address: str) -> tuple[int, bytes]:
        await asyncio.sleep(10)
        return 200, b""

    monkeypatch.setattr(cimd, "CIMD_TIMEOUT_SECONDS", 0.05)
    documents = MetadataDocuments(resolver=FakeMetadataHost().resolve, fetcher=slow)
    with pytest.raises(MetadataError):
        await documents.get(CLIENT_ID)


async def test_unusable_redirect_uris_in_a_document_are_ignored() -> None:
    host = FakeMetadataHost()
    host.documents[CLIENT_ID] = {
        **host.documents[CLIENT_ID],
        "redirect_uris": ["cursor://anysphere.cursor-mcp/oauth/callback", REDIRECT, None],
    }
    assert (await host.documents_store().get(CLIENT_ID)).redirect_uris == (REDIRECT,)


async def test_a_failure_is_remembered_for_a_minute() -> None:
    host = FakeMetadataHost()
    host.status = 500
    documents = host.documents_store()
    for _ in range(3):
        with pytest.raises(MetadataError):
            await documents.get(CLIENT_ID)
    assert len(host.fetched) == 1


def test_a_non_ascii_client_id_url_is_refused() -> None:
    assert not metadata_url("https://exämple.com/c.json")
    assert not metadata_url("https://client.example.com/clïent.json")
