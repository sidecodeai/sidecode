"""A71 Addendum 2: access tokens for assistants that take a static key instead of a sign-in page."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway.mcp.limits import ACCESS_KEY_SECONDS
from rc_gateway.state import GatewayState

from ..conftest import ORIGIN, add_member, close_code_for
from .oauth import connect, list_tools_request, mcp_post, use_fake_host


def create(client: TestClient, auth: dict[str, str], name: Any = "Muse") -> Any:
    return client.post("/api/connected-apps/tokens", json={"name": name}, headers=auth)


def with_key(client: TestClient, key: str) -> Any:
    return client.post(
        "/mcp",
        json=list_tools_request(),
        headers={"X-API-Key": key, "Accept": "application/json, text/event-stream"},
    )


def test_a_token_is_shown_once_and_works_as_bearer_and_as_an_api_key(
    client: TestClient, auth: dict[str, str]
) -> None:
    answer = create(client, auth)
    assert answer.status_code == 201
    body = answer.json()
    assert set(body) == {"id", "name", "token", "expires_at", "created_at"}
    assert body["name"] == "Muse"
    assert body["token"].startswith("sco_pat_") and len(body["token"]) == 8 + 43
    assert body["expires_at"] - body["created_at"] == ACCESS_KEY_SECONDS * 1000
    assert mcp_post(client, body["token"], list_tools_request()).status_code == 200
    assert with_key(client, body["token"]).status_code == 200
    [row] = client.get("/api/connected-apps", headers=auth).json()["apps"]
    assert row["kind"] == "token" and row["id"] == body["id"]
    assert row["host"] is None and row["verified"] is False
    assert row["expires_at"] == body["expires_at"]
    assert "token" not in row


def test_oauth_rows_say_their_kind_and_expire_never(
    client: TestClient, auth: dict[str, str]
) -> None:
    use_fake_host(client)
    connect(client, auth)
    [row] = client.get("/api/connected-apps", headers=auth).json()["apps"]
    assert row["kind"] == "oauth" and row["expires_at"] is None
    assert row["host"] == "client.example.com"


@pytest.mark.parametrize("name", ["", "   ", "n" * 61, 7, None, "‮\u0007"])
def test_a_token_needs_a_name_of_1_to_60_characters(
    client: TestClient, auth: dict[str, str], name: Any
) -> None:
    answer = create(client, auth, name)
    assert answer.status_code == 400
    assert answer.json()["error"]["code"] == "bad_request"


def test_at_most_ten_live_tokens(client: TestClient, auth: dict[str, str]) -> None:
    made = [create(client, auth, f"key {index}") for index in range(10)]
    assert all(answer.status_code == 201 for answer in made)
    refused = create(client, auth, "eleven")
    assert refused.status_code == 409
    assert refused.json()["error"] == {
        "code": "conflict",
        "message": "You can have at most 10 access tokens.",
    }
    assert (
        client.delete(f"/api/connected-apps/{made[0].json()['id']}", headers=auth).status_code
        == 204
    )
    assert create(client, auth, "eleven").status_code == 201
    client.cookies.clear()
    assert create(client, {}, "signed out").status_code == 401


def test_a_token_works_nowhere_but_mcp(client: TestClient, auth: dict[str, str]) -> None:
    key = create(client, auth).json()["token"]
    bearer = {"Authorization": f"Bearer {key}"}
    # The sign-in left its cookie in the client: a request with only the key carries nothing else.
    client.cookies.clear()
    for path in ("/api/session", "/api/devices", "/api/connected-apps"):
        assert client.get(path, headers=bearer).status_code == 401
        assert client.get(path, headers={"X-API-Key": key}).status_code == 401
    assert close_code_for(client, "/ws/app", headers=bearer) == 4401


def test_x_api_key_takes_only_a_persons_access_token(
    client: TestClient, auth: dict[str, str], token: str
) -> None:
    use_fake_host(client)
    oauth = connect(client, auth)["access_token"]
    for value in (oauth, token, "nonsense"):
        answer = with_key(client, value)
        assert answer.status_code == 401
        assert 'error="invalid_token"' in answer.headers["www-authenticate"]


def test_disconnect_and_every_revocation_end_tokens(
    client: TestClient, auth: dict[str, str]
) -> None:
    key = create(client, auth).json()["token"]
    app_id = client.get("/api/connected-apps", headers=auth).json()["apps"][0]["id"]
    assert client.delete(f"/api/connected-apps/{app_id}", headers=auth).status_code == 204
    assert with_key(client, key).status_code == 401
    member = add_member(client, auth, "paul")
    theirs = create(client, member).json()["token"]
    assert (
        client.patch("/api/users/paul", json={"state": "disabled"}, headers=auth).status_code == 200
    )
    assert with_key(client, theirs).status_code == 401


def test_a_cookie_creation_needs_the_gateways_origin(client: TestClient, token: str) -> None:
    client.cookies.set("rc_session", token)
    refused = client.post(
        "/api/connected-apps/tokens", json={"name": "x"}, headers={"Origin": "https://evil.example"}
    )
    allowed = client.post(
        "/api/connected-apps/tokens", json={"name": "x"}, headers={"Origin": ORIGIN}
    )
    client.cookies.clear()
    assert refused.status_code == 403
    assert allowed.status_code == 201


def test_a_token_is_rate_limited_like_a_grant(client: TestClient, auth: dict[str, str]) -> None:
    key = create(client, auth).json()["token"]
    statuses = [with_key(client, key).status_code for _ in range(121)]
    assert statuses[:120] == [200] * 120
    assert statuses[120] == 429


def test_a_token_carries_the_current_consent_version(
    client: TestClient, auth: dict[str, str], state: GatewayState
) -> None:
    create(client, auth)
    [grant] = client.portal.call(state.grants.list_for, "admin")  # type: ignore[union-attr]
    assert grant.consent_version == 1
    assert grant.kind == "token"
