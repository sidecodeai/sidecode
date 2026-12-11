"""A71: the connection page's API, the ticket, and the redirect a decision makes."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ..conftest import ORIGIN, add_member
from .oauth import (
    CLIENT_ID,
    REDIRECT,
    ask,
    authorize_query,
    decide,
    redirect_params,
    use_fake_host,
)


@pytest.fixture(autouse=True)
def metadata_host(client: TestClient) -> None:
    use_fake_host(client)


def test_signed_out_is_401(client: TestClient) -> None:
    assert client.get("/api/connect/request", params=authorize_query()).status_code == 401
    assert (
        client.post("/api/connect/decision", json={"request": "x", "allow": True}).status_code
        == 401
    )


def test_a_valid_request_names_the_client_and_the_account(
    client: TestClient, auth: dict[str, str]
) -> None:
    answer = ask(client, auth)
    assert answer.status_code == 200
    body = answer.json()
    assert body["client"] == {"name": "Example App", "host": "client.example.com", "verified": True}
    assert body["account"] == "admin"
    assert isinstance(body["request"], str) and body["request"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"client_id": None},
        {"client_id": "scd_unknown"},
        {"client_id": "https://client.example.com/missing.json"},
        {"redirect_uri": "https://client.example.com/other"},
        {"redirect_uri": None},
        {"redirect_uri": "https://attacker.example.net/callback"},
    ],
)
def test_a_bad_client_or_redirect_is_shown_not_redirected(
    client: TestClient, auth: dict[str, str], overrides: dict[str, str | None]
) -> None:
    answer = ask(client, auth, **overrides)
    assert answer.status_code == 400
    assert answer.json()["error"] == "invalid_request"
    assert "redirect" not in answer.json()


def test_a_loopback_redirect_matches_with_any_port(
    client: TestClient, auth: dict[str, str]
) -> None:
    assert ask(client, auth, redirect_uri="http://127.0.0.1:51234/callback").status_code == 200
    assert ask(client, auth, redirect_uri="http://127.0.0.1:51234/other").status_code == 400


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"code_challenge": None}, "invalid_request"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"code_challenge": "short"}, "invalid_request"),
        ({"scope": "admin"}, "invalid_scope"),
        ({"resource": "https://elsewhere.example.com/mcp"}, "invalid_target"),
    ],
)
def test_other_errors_go_back_to_the_client_with_state_and_iss(
    client: TestClient, auth: dict[str, str], overrides: dict[str, str | None], error: str
) -> None:
    answer = ask(client, auth, **overrides)
    assert answer.status_code == 200
    location = answer.json()["redirect"]
    assert location.startswith(REDIRECT + "?")
    params = redirect_params(location)
    assert params["error"] == error
    assert params["state"] == "st-1"
    assert params["iss"] == ORIGIN


def test_scope_and_resource_may_be_left_out(client: TestClient, auth: dict[str, str]) -> None:
    assert ask(client, auth, scope=None, resource=None).json().keys() >= {"request"}


def test_allow_redirects_with_a_code_state_and_iss(
    client: TestClient, auth: dict[str, str]
) -> None:
    ticket = ask(client, auth).json()["request"]
    answer = decide(client, auth, ticket)
    assert answer.status_code == 200
    params = redirect_params(answer.json()["redirect"])
    assert params["code"].startswith("scc_")
    assert params["state"] == "st-1"
    assert params["iss"] == ORIGIN
    apps = client.get("/api/connected-apps", headers=auth).json()["apps"]
    assert [(app["name"], app["host"], app["verified"]) for app in apps] == [
        ("Example App", "client.example.com", True)
    ]
    assert apps[0]["last_used_at"] is None


def test_deny_redirects_with_access_denied_and_makes_no_grant(
    client: TestClient, auth: dict[str, str]
) -> None:
    ticket = ask(client, auth).json()["request"]
    params = redirect_params(decide(client, auth, ticket, allow=False).json()["redirect"])
    assert params["error"] == "access_denied"
    assert params["iss"] == ORIGIN and params["state"] == "st-1"
    assert "code" not in params
    assert client.get("/api/connected-apps", headers=auth).json()["apps"] == []


def test_a_ticket_belongs_to_the_account_that_loaded_the_page(
    client: TestClient, auth: dict[str, str]
) -> None:
    ticket = ask(client, auth).json()["request"]
    other = add_member(client, auth, "mallory")
    answer = decide(client, other, ticket)
    assert answer.status_code == 400
    assert answer.json()["error"] == "invalid_request"
    assert decide(client, auth, ticket).status_code == 200


def test_a_ticket_is_spent_by_the_first_decision(client: TestClient, auth: dict[str, str]) -> None:
    ticket = ask(client, auth).json()["request"]
    assert decide(client, auth, ticket).status_code == 200
    assert decide(client, auth, ticket).status_code == 400


@pytest.mark.parametrize("ticket", ["", "x.y", "not-a-ticket"])
def test_a_forged_ticket_is_refused(client: TestClient, auth: dict[str, str], ticket: str) -> None:
    assert decide(client, auth, ticket).status_code == 400


def test_the_decision_uses_the_query_the_page_loaded(
    client: TestClient, auth: dict[str, str]
) -> None:
    loopback = "http://127.0.0.1:9999/callback"
    ticket = ask(client, auth, redirect_uri=loopback, state="s2").json()["request"]
    location = decide(client, auth, ticket).json()["redirect"]
    assert location.startswith(loopback + "?")
    assert redirect_params(location)["state"] == "s2"


def test_a_cookie_decision_needs_the_gateways_origin(
    client: TestClient, auth: dict[str, str], token: str
) -> None:
    ticket = ask(client, auth).json()["request"]
    client.cookies.set("rc_session", token)
    refused = client.post(
        "/api/connect/decision",
        json={"request": ticket, "allow": True},
        headers={"Origin": "https://evil.example.com"},
    )
    assert refused.status_code == 403
    allowed = client.post(
        "/api/connect/decision", json={"request": ticket, "allow": True}, headers={"Origin": ORIGIN}
    )
    assert allowed.status_code == 200
    client.cookies.clear()


def test_a_repeated_parameter_is_refused(client: TestClient, auth: dict[str, str]) -> None:
    query: list[tuple[str, str | int | float | bool | None]] = [
        *authorize_query().items(),
        ("client_id", CLIENT_ID),
    ]
    answer = client.get("/api/connect/request", params=query, headers=auth)
    assert answer.status_code == 400


def test_allow_again_replaces_the_grant(client: TestClient, auth: dict[str, str]) -> None:
    for _ in range(2):
        decide(client, auth, ask(client, auth).json()["request"])
    assert len(client.get("/api/connected-apps", headers=auth).json()["apps"]) == 1


def test_a_state_longer_than_2048_characters_is_refused(
    client: TestClient, auth: dict[str, str]
) -> None:
    assert ask(client, auth, state="s" * 2049).status_code == 400
    assert ask(client, auth, state="s" * 2048).status_code == 200


@pytest.mark.parametrize(
    "redirect_uri",
    [
        "http://evil.example\\@127.0.0.1:5555/callback",
        "http://evil.example@127.0.0.1:5555/callback",
        "http://127.0.0.1:5555/callback#frag",
        "http://127.0.0.1:5555/callback\\..\\x",
        "HTTP://127.0.0.1:5555/callback",
        "http://127.0.0.1:5555/callback?",
        "http://127.0.0.1:5555/call back",
    ],
)
def test_a_redirect_uri_every_parser_does_not_read_alike_is_refused(
    client: TestClient, auth: dict[str, str], redirect_uri: str
) -> None:
    answer = ask(client, auth, redirect_uri=redirect_uri)
    assert answer.status_code == 400
    assert "redirect" not in answer.json()


def test_a_registered_client_is_shown_under_the_redirect_in_use(
    client: TestClient, auth: dict[str, str]
) -> None:
    uris = ["https://a.example.org/cb", "https://b.example.net/cb"]
    client_id = client.post("/oauth/register", json={"redirect_uris": uris}).json()["client_id"]
    answer = ask(client, auth, client_id=client_id, redirect_uri=uris[1])
    assert answer.json()["client"]["host"] == "b.example.net"
    decide(client, auth, answer.json()["request"])
    [app] = client.get("/api/connected-apps", headers=auth).json()["apps"]
    assert app["host"] == "b.example.net"


@pytest.mark.parametrize("client_id", ["scd_é.x", "https://exämple.com/c.json", "scd_\u0000"])
def test_a_non_ascii_client_id_is_invalid_not_an_error(
    client: TestClient, auth: dict[str, str], client_id: str
) -> None:
    answer = ask(client, auth, client_id=client_id)
    assert answer.status_code == 400


@pytest.mark.parametrize("ticket", ["é.x", "ticketé.sig", "☃"])
def test_a_non_ascii_ticket_is_invalid_not_an_error(
    client: TestClient, auth: dict[str, str], ticket: str
) -> None:
    assert decide(client, auth, ticket).status_code == 400


def test_each_account_loads_30_requests_and_decides_10_times_a_minute(
    client: TestClient, auth: dict[str, str]
) -> None:
    loads = [ask(client, auth).status_code for _ in range(31)]
    assert loads[:30] == [200] * 30 and loads[30] == 429
    decisions = [decide(client, auth, "x").status_code for _ in range(11)]
    assert decisions[:10] == [400] * 10 and decisions[10] == 429
    other = add_member(client, auth, "quinn")
    assert ask(client, other).status_code == 200
    assert decide(client, other, "x").status_code == 400
