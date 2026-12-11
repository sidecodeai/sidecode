"""A71: connector tokens work only at /mcp, session tokens never there, and every path that signs
an account out everywhere disconnects its apps."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from rc_gateway.signins import revoke_sign_ins
from rc_gateway.state import GatewayState

from ..conftest import MEMBER_PASSWORD, ORIGIN, PASSWORD, add_member, close_code_for
from .oauth import connect, list_tools_request, mcp_post, use_fake_host


@pytest.fixture(autouse=True)
def metadata_host(client: TestClient) -> None:
    use_fake_host(client)


def works(client: TestClient, access_token: str) -> bool:
    return bool(mcp_post(client, access_token, list_tools_request()).status_code == 200)


@pytest.mark.parametrize(
    "path",
    ["/api/session", "/api/devices", "/api/sessions", "/api/preferences", "/api/connected-apps"],
)
def test_a_connector_token_is_refused_by_every_api_route(
    client: TestClient, auth: dict[str, str], path: str
) -> None:
    tokens = connect(client, auth)
    for value in (tokens["access_token"], tokens["refresh_token"]):
        assert client.get(path, headers={"Authorization": f"Bearer {value}"}).status_code == 401


def test_a_connector_token_cannot_open_an_app_socket(
    client: TestClient, auth: dict[str, str]
) -> None:
    tokens = connect(client, auth)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert close_code_for(client, "/ws/app", headers=headers) == 4401


def test_a_session_token_is_refused_at_mcp(client: TestClient, token: str) -> None:
    assert mcp_post(client, token, list_tools_request()).status_code == 401


def test_a_device_token_is_refused_at_mcp(client: TestClient, auth: dict[str, str]) -> None:
    from ..conftest import enroll_device

    device_token = enroll_device(client, auth)["device_token"]
    assert mcp_post(client, device_token, list_tools_request()).status_code == 401


def test_a_foreign_origin_is_403_and_the_gateways_own_is_fine(
    client: TestClient, auth: dict[str, str]
) -> None:
    access = connect(client, auth)["access_token"]
    foreign = mcp_post(client, access, list_tools_request(), Origin="https://evil.example.com")
    assert foreign.status_code == 403
    own = mcp_post(client, access, list_tools_request(), Origin=ORIGIN)
    assert own.status_code == 200
    assert (
        mcp_post(client, None, list_tools_request(), Origin="https://evil.example.com").status_code
        == 403
    )


def test_another_host_header_is_refused(client: TestClient, auth: dict[str, str]) -> None:
    access = connect(client, auth)["access_token"]
    assert (
        mcp_post(client, access, list_tools_request(), Host="evil.example.com").status_code == 421
    )


def test_120_requests_per_grant_a_minute(client: TestClient, auth: dict[str, str]) -> None:
    access = connect(client, auth)["access_token"]
    statuses = [mcp_post(client, access, list_tools_request()).status_code for _ in range(121)]
    assert statuses[:120] == [200] * 120
    assert statuses[120] == 429


def test_disconnect_in_settings_ends_the_connection(
    client: TestClient, auth: dict[str, str]
) -> None:
    access = connect(client, auth)["access_token"]
    app_id = client.get("/api/connected-apps", headers=auth).json()["apps"][0]["id"]
    assert client.delete(f"/api/connected-apps/{app_id}", headers=auth).status_code == 204
    assert not works(client, access)
    assert client.delete(f"/api/connected-apps/{app_id}", headers=auth).status_code == 404


def test_another_account_cannot_see_or_disconnect_the_app(
    client: TestClient, auth: dict[str, str]
) -> None:
    access = connect(client, auth)["access_token"]
    app_id = client.get("/api/connected-apps", headers=auth).json()["apps"][0]["id"]
    other = add_member(client, auth, "mallory")
    assert client.get("/api/connected-apps", headers=other).json()["apps"] == []
    assert client.delete(f"/api/connected-apps/{app_id}", headers=other).status_code == 404
    assert works(client, access)


def test_last_used_is_recorded(client: TestClient, auth: dict[str, str]) -> None:
    access = connect(client, auth)["access_token"]
    assert works(client, access)
    assert client.get("/api/connected-apps", headers=auth).json()["apps"][0]["last_used_at"]


def test_disabling_an_account_disconnects_its_apps(
    client: TestClient, auth: dict[str, str]
) -> None:
    member = add_member(client, auth, "bob")
    access = connect(client, member)["access_token"]
    assert works(client, access)
    assert (
        client.patch("/api/users/bob", json={"state": "disabled"}, headers=auth).status_code == 200
    )
    assert not works(client, access)


def test_deleting_an_account_deletes_its_apps(
    client: TestClient, auth: dict[str, str], state: GatewayState
) -> None:
    member = add_member(client, auth, "carol")
    access = connect(client, member)["access_token"]
    assert client.delete("/api/users/carol", headers=auth).status_code == 200
    assert not works(client, access)
    assert client.portal.call(state.grants.list_for, "carol") == []  # type: ignore[union-attr]


def test_revoking_every_sign_in_disconnects_every_app(
    client: TestClient, auth: dict[str, str], state: GatewayState
) -> None:
    access = connect(client, auth)["access_token"]
    client.portal.call(revoke_sign_ins, state, "admin")  # type: ignore[union-attr]
    assert not works(client, access)


def test_changing_the_password_keeps_the_apps(client: TestClient, auth: dict[str, str]) -> None:
    member = add_member(client, auth, "dave")
    access = connect(client, member)["access_token"]
    changed = client.post(
        "/api/password",
        json={"current_password": MEMBER_PASSWORD, "new_password": MEMBER_PASSWORD + "x"},
        headers=member,
    )
    assert changed.status_code == 200
    assert works(client, access)


def test_signing_out_of_one_session_keeps_the_apps(
    client: TestClient, auth: dict[str, str]
) -> None:
    access = connect(client, auth)["access_token"]
    assert client.post("/api/logout", headers=auth).status_code in (200, 204)
    assert works(client, access)
    assert PASSWORD


def test_a_failing_token_always_gets_the_challenge_never_a_limit(
    client: TestClient, auth: dict[str, str]
) -> None:
    access = connect(client, auth)["access_token"]
    for token in ["sco_at_wrong"] * 100 + [None] * 100:
        answer = mcp_post(client, token, list_tools_request())
        assert answer.status_code == 401
        assert answer.headers["www-authenticate"].startswith("Bearer resource_metadata=")
    assert works(client, access)
