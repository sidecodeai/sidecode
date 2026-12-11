"""Helpers for the connector's OAuth tests: a fake metadata host, PKCE, and the whole dance."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from rc_gateway.mcp.cimd import MetadataDocuments

from ..conftest import ORIGIN

CLIENT_ID = "https://client.example.com/oauth/client.json"
REDIRECT = "https://client.example.com/callback"
PUBLIC_ADDRESS = "93.184.216.34"
VERIFIER = "v" * 43 + "-._~0123456789"
RESOURCE = f"{ORIGIN}/mcp"


def challenge(verifier: str = VERIFIER) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class FakeMetadataHost:
    """Answers metadata fetches from a dict; records which address each fetch was pinned to."""

    def __init__(self) -> None:
        self.documents: dict[str, Any] = {
            CLIENT_ID: {
                "client_id": CLIENT_ID,
                "client_name": "Example‮ App\x07",
                "redirect_uris": [REDIRECT, "http://127.0.0.1/callback"],
                "logo_uri": "https://client.example.com/logo.png",
            }
        }
        self.addresses: dict[str, list[str]] = {"client.example.com": [PUBLIC_ADDRESS]}
        self.status = 200
        self.fetched: list[tuple[str, str]] = []

    async def resolve(self, host: str) -> list[str]:
        return list(self.addresses.get(host, []))

    async def fetch(self, url: str, address: str) -> tuple[int, bytes]:
        self.fetched.append((url, address))
        document = self.documents.get(url)
        body = document if isinstance(document, bytes) else json.dumps(document).encode()
        return self.status, body

    def documents_store(self) -> MetadataDocuments:
        return MetadataDocuments(resolver=self.resolve, fetcher=self.fetch)


def use_fake_host(client: TestClient) -> FakeMetadataHost:
    host = FakeMetadataHost()
    client.app.state.mcp.clients.documents = host.documents_store()  # type: ignore[attr-defined]
    return host


def authorize_query(**overrides: str | None) -> dict[str, str]:
    query: dict[str, str | None] = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT,
        "code_challenge": challenge(),
        "code_challenge_method": "S256",
        "state": "st-1",
        "scope": "sidecode",
        "resource": RESOURCE,
    }
    query.update(overrides)
    return {key: value for key, value in query.items() if value is not None}


def redirect_params(location: str) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(urlsplit(location).query).items()}


def ask(client: TestClient, auth: dict[str, str], **overrides: str | None) -> Any:
    return client.get("/api/connect/request", params=authorize_query(**overrides), headers=auth)


def decide(client: TestClient, auth: dict[str, str], ticket: str, allow: bool = True) -> Any:
    return client.post(
        "/api/connect/decision", json={"request": ticket, "allow": allow}, headers=auth
    )


def code_for(
    client: TestClient, auth: dict[str, str], client_id: str = CLIENT_ID, redirect: str = REDIRECT
) -> str:
    answer = ask(client, auth, client_id=client_id, redirect_uri=redirect)
    assert answer.status_code == 200, answer.text
    decided = decide(client, auth, answer.json()["request"])
    assert decided.status_code == 200, decided.text
    return redirect_params(decided.json()["redirect"])["code"]


def token_request(client: TestClient, **form: str) -> Any:
    return client.post("/oauth/token", data=form)


def exchange(
    client: TestClient, code: str, client_id: str = CLIENT_ID, redirect: str = REDIRECT
) -> Any:
    return token_request(
        client,
        grant_type="authorization_code",
        code=code,
        redirect_uri=redirect,
        client_id=client_id,
        code_verifier=VERIFIER,
        resource=RESOURCE,
    )


def connect(
    client: TestClient, auth: dict[str, str], client_id: str = CLIENT_ID, redirect: str = REDIRECT
) -> dict[str, Any]:
    """The whole dance: the page's request and Allow, then the client's code exchange."""
    issued = exchange(client, code_for(client, auth, client_id, redirect), client_id, redirect)
    assert issued.status_code == 200, issued.text
    tokens: dict[str, Any] = issued.json()
    return tokens


def mcp_post(client: TestClient, token: str | None, body: Any, **headers: str) -> Any:
    sent = {"Accept": "application/json, text/event-stream", **headers}
    if token is not None:
        sent["Authorization"] = f"Bearer {token}"
    return client.post("/mcp", json=body, headers=sent)


def list_tools_request() -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
