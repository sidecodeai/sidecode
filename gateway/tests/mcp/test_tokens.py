"""A71: the token endpoint: PKCE, single-use codes, refresh rotation, revocation and limits."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from rc_gateway.mcp.limits import ACCESS_TOKEN_SECONDS

from ..conftest import add_member
from .oauth import (
    CLIENT_ID,
    REDIRECT,
    RESOURCE,
    VERIFIER,
    code_for,
    connect,
    exchange,
    list_tools_request,
    mcp_post,
    token_request,
    use_fake_host,
)


@pytest.fixture(autouse=True)
def metadata_host(client: TestClient) -> None:
    use_fake_host(client)


def refresh(client: TestClient, refresh_token: str, client_id: str = CLIENT_ID) -> Any:
    return token_request(
        client, grant_type="refresh_token", refresh_token=refresh_token, client_id=client_id
    )


def works(client: TestClient, access_token: str) -> bool:
    return bool(mcp_post(client, access_token, list_tools_request()).status_code == 200)


def test_a_code_becomes_opaque_tokens(client: TestClient, auth: dict[str, str]) -> None:
    answer = exchange(client, code_for(client, auth))
    assert answer.status_code == 200
    assert answer.headers["cache-control"] == "no-store"
    body = answer.json()
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == ACCESS_TOKEN_SECONDS
    assert body["scope"] == "sidecode"
    assert body["access_token"].startswith("sco_at_") and len(body["access_token"]) == 7 + 43
    assert body["refresh_token"].startswith("sco_rt_")
    assert works(client, body["access_token"])


def test_only_hashes_are_stored(client: TestClient, auth: dict[str, str]) -> None:
    import sqlite3

    tokens = connect(client, auth)
    path = client.app.state.gateway.config.db_path("auth.sqlite3")  # type: ignore[attr-defined]
    with sqlite3.connect(path) as connection:
        dump = "\n".join(connection.iterdump())
    assert tokens["access_token"] not in dump
    assert tokens["refresh_token"] not in dump


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("code_verifier", "w" * 43),
        ("code_verifier", "é" * 43),
        ("redirect_uri", "https://client.example.com/other"),
        ("client_id", "https://other.example.com/c.json"),
    ],
)
def test_the_exchange_checks_pkce_the_uri_and_the_client(
    client: TestClient, auth: dict[str, str], field: str, value: str
) -> None:
    form = {
        "grant_type": "authorization_code",
        "code": code_for(client, auth),
        "redirect_uri": REDIRECT,
        "client_id": CLIENT_ID,
        "code_verifier": VERIFIER,
        field: value,
    }
    answer = token_request(client, **form)
    assert answer.status_code == 400
    assert answer.json()["error"] == "invalid_grant"


def test_a_different_resource_is_invalid_target(client: TestClient, auth: dict[str, str]) -> None:
    form = {
        "grant_type": "authorization_code",
        "code": code_for(client, auth),
        "redirect_uri": REDIRECT,
        "client_id": CLIENT_ID,
        "code_verifier": VERIFIER,
        "resource": "https://elsewhere.example.com/mcp",
    }
    assert token_request(client, **form).json()["error"] == "invalid_target"


def test_a_code_used_twice_revokes_what_it_issued(client: TestClient, auth: dict[str, str]) -> None:
    code = code_for(client, auth)
    first = exchange(client, code).json()
    second = exchange(client, code)
    assert second.status_code == 400 and second.json()["error"] == "invalid_grant"
    assert not works(client, first["access_token"])
    assert refresh(client, first["refresh_token"]).json()["error"] == "invalid_grant"


def test_refresh_rotates_both_tokens(client: TestClient, auth: dict[str, str]) -> None:
    first = connect(client, auth)
    answer = refresh(client, first["refresh_token"])
    assert answer.status_code == 200
    second = answer.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert works(client, second["access_token"])
    assert refresh(client, second["refresh_token"]).status_code == 200


def test_a_rotated_refresh_token_used_again_revokes_the_grant(
    client: TestClient, auth: dict[str, str]
) -> None:
    first = connect(client, auth)
    second = refresh(client, first["refresh_token"]).json()
    replayed = refresh(client, first["refresh_token"])
    assert replayed.json()["error"] == "invalid_grant"
    assert not works(client, second["access_token"])
    assert refresh(client, second["refresh_token"]).status_code == 400
    assert client.get("/api/connected-apps", headers=auth).json()["apps"] == []


def test_a_refresh_token_belongs_to_its_client(client: TestClient, auth: dict[str, str]) -> None:
    tokens = connect(client, auth)
    other = refresh(client, tokens["refresh_token"], client_id="https://x.example.com/c.json")
    assert other.json()["error"] == "invalid_grant"
    assert refresh(client, tokens["refresh_token"]).status_code == 200


def test_errors_follow_rfc_6749(client: TestClient) -> None:
    assert token_request(client, grant_type="password").json()["error"] == "unsupported_grant_type"
    assert token_request(client, grant_type="authorization_code").json()["error"] == (
        "invalid_request"
    )
    as_json = client.post("/oauth/token", json={"grant_type": "refresh_token"})
    assert as_json.status_code == 400 and as_json.json()["error"] == "invalid_request"
    repeated = client.post(
        "/oauth/token",
        content="grant_type=refresh_token&grant_type=refresh_token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert repeated.json()["error"] == "invalid_request"


def test_unknown_tokens_count_against_the_address(client: TestClient) -> None:
    statuses = [refresh(client, "sco_rt_unknown").status_code for _ in range(61)]
    assert statuses[:60] == [400] * 60
    assert statuses[60] == 429


def test_a_flood_from_one_address_never_locks_a_grant_out(
    client: TestClient, auth: dict[str, str]
) -> None:
    tokens = connect(client, auth)
    for _ in range(61):
        refresh(client, "sco_rt_unknown", client_id=CLIENT_ID)
    assert refresh(client, "sco_rt_unknown").status_code == 429
    assert refresh(client, tokens["refresh_token"]).status_code == 200


def test_a_known_token_counts_against_its_grant(client: TestClient, auth: dict[str, str]) -> None:
    current = connect(client, auth)["refresh_token"]
    for _ in range(29):
        answer = refresh(client, current)
        assert answer.status_code == 200
        current = answer.json()["refresh_token"]
    assert refresh(client, current).status_code == 429
    other = add_member(client, auth, "nina")
    assert refresh(client, connect(client, other)["refresh_token"]).status_code == 200


def test_revocations_count_against_the_address(client: TestClient) -> None:
    for _ in range(61):
        assert client.post("/oauth/revoke", data={"token": "x"}).status_code == 200
    limiter = client.app.state.mcp.revocation_limiter  # type: ignore[attr-defined]
    assert limiter.limited("testclient")


def test_revoking_the_refresh_token_disconnects(client: TestClient, auth: dict[str, str]) -> None:
    tokens = connect(client, auth)
    answer = client.post(
        "/oauth/revoke", data={"token": tokens["refresh_token"], "client_id": CLIENT_ID}
    )
    assert answer.status_code == 200
    assert not works(client, tokens["access_token"])
    assert client.get("/api/connected-apps", headers=auth).json()["apps"] == []


def test_revoking_an_access_token_keeps_the_grant(client: TestClient, auth: dict[str, str]) -> None:
    tokens = connect(client, auth)
    client.post("/oauth/revoke", data={"token": tokens["access_token"], "client_id": CLIENT_ID})
    assert not works(client, tokens["access_token"])
    assert refresh(client, tokens["refresh_token"]).status_code == 200


@pytest.mark.parametrize(
    "form", [{"token": "nonsense", "client_id": CLIENT_ID}, {"token": "sco_at_x"}, {}]
)
def test_revoke_always_answers_200(client: TestClient, form: dict[str, str]) -> None:
    assert client.post("/oauth/revoke", data=form).status_code == 200


def test_reconnecting_revokes_the_old_grants_tokens(
    client: TestClient, auth: dict[str, str]
) -> None:
    first = connect(client, auth)
    second = connect(client, auth)
    assert not works(client, first["access_token"])
    assert works(client, second["access_token"])


def test_the_resource_may_be_given_on_refresh(client: TestClient, auth: dict[str, str]) -> None:
    tokens = connect(client, auth)
    answer = token_request(
        client,
        grant_type="refresh_token",
        refresh_token=tokens["refresh_token"],
        client_id=CLIENT_ID,
        resource=RESOURCE,
    )
    assert answer.status_code == 200
