"""A71: Dynamic Client Registration for public clients, with nothing stored (Addendum 3)."""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway.mcp.client_ids import ClientIds

from .oauth import ask, code_for, exchange


def register(client: TestClient, **body: Any) -> Any:
    return client.post("/oauth/register", json=body)


def test_a_public_client_registers_and_gets_no_secret(client: TestClient) -> None:
    answer = register(
        client,
        client_name="Claude Code",
        redirect_uris=["http://localhost:43123/callback"],
        token_endpoint_auth_method="none",
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
    )
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["client_id"].startswith("scd_")
    assert "client_secret" not in body
    assert body["token_endpoint_auth_method"] == "none"
    assert body["redirect_uris"] == ["http://localhost:43123/callback"]


def test_registering_stores_nothing(client: TestClient) -> None:
    register(client, redirect_uris=["https://a.example.com/cb"])
    path = client.app.state.gateway.config.db_path("auth.sqlite3")  # type: ignore[attr-defined]
    with sqlite3.connect(path) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master")}
        rows = sum(
            connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in tables
            if table.startswith("mcp_") and not table.endswith("_idx")
        )
    assert "mcp_clients" not in tables
    assert rows == 0


def test_unusable_redirect_uris_are_ignored_not_fatal(
    client: TestClient, auth: dict[str, str]
) -> None:
    registered = register(
        client,
        client_name="Grok",
        redirect_uris=[
            "cursor://anysphere.cursor-mcp/oauth/callback",
            "http://evil.example.com/cb",
            "https://grok.example.com/cb",
            7,
        ],
    ).json()
    assert registered["redirect_uris"] == ["https://grok.example.com/cb"]
    client_id = registered["client_id"]
    usable = ask(client, auth, client_id=client_id, redirect_uri="https://grok.example.com/cb")
    assert usable.status_code == 200
    assert usable.json()["client"] == {
        "name": "Grok",
        "host": "grok.example.com",
        "verified": False,
    }
    ignored = ask(
        client,
        auth,
        client_id=client_id,
        redirect_uri="cursor://anysphere.cursor-mcp/oauth/callback",
    )
    assert ignored.status_code == 400


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"redirect_uris": []}, "invalid_redirect_uri"),
        ({"redirect_uris": ["http://evil.example.com/cb", "myapp://cb"]}, "invalid_redirect_uri"),
        ({"redirect_uris": "https://a.example.com/cb"}, "invalid_redirect_uri"),
        (
            {"redirect_uris": ["https://a.example.com/cb"], "token_endpoint_auth_method": "x"},
            "invalid_client_metadata",
        ),
        (
            {"redirect_uris": ["https://a.example.com/cb"], "grant_types": ["password"]},
            "invalid_client_metadata",
        ),
        (
            {"redirect_uris": [f"https://a.example.com/{index}/{'p' * 60}" for index in range(30)]},
            "invalid_client_metadata",
        ),
    ],
)
def test_unusable_metadata_is_refused(client: TestClient, body: dict[str, Any], error: str) -> None:
    answer = register(client, **body)
    assert answer.status_code == 400
    assert answer.json()["error"] == error


def test_a_registered_client_completes_the_flow(client: TestClient, auth: dict[str, str]) -> None:
    redirect = "http://127.0.0.1:43123/callback"
    client_id = register(client, client_name="CLI", redirect_uris=[redirect]).json()["client_id"]
    issued = exchange(client, code_for(client, auth, client_id, redirect), client_id, redirect)
    assert issued.status_code == 200, issued.text


@pytest.mark.parametrize(
    "tamper",
    [
        lambda value: value[:-2] + ("AA" if not value.endswith("AA") else "BB"),
        lambda value: value.replace("scd_", "scd_x", 1),
        lambda value: "scd_" + "a" * 2100 + "." + value.rsplit(".", 1)[1],
        lambda value: value.split(".")[0],
    ],
)
def test_an_id_this_gateway_did_not_sign_is_unknown(
    client: TestClient, auth: dict[str, str], tamper: Any
) -> None:
    redirect = "https://app.example.org/cb"
    client_id = register(client, redirect_uris=[redirect]).json()["client_id"]
    answer = ask(client, auth, client_id=tamper(client_id), redirect_uri=redirect)
    assert answer.status_code == 400
    assert answer.json()["error"] == "invalid_request"


def test_another_gateways_id_is_unknown() -> None:
    ours, theirs = ClientIds("one-secret"), ClientIds("another-secret")
    client_id = theirs.issue(("https://a.example.com/cb",), "App", 1)
    assert ours.read(client_id) is None
    assert theirs.read(client_id) is not None


def test_three_hundred_registrations_per_address_per_hour(client: TestClient) -> None:
    statuses = [
        register(client, redirect_uris=["https://a.example.com/cb"]).status_code for _ in range(301)
    ]
    assert statuses[:300] == [201] * 300
    assert statuses[300] == 429
