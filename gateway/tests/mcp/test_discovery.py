"""A71: the discovery documents, the 401 challenge, and the paths the web app never answers."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rc_gateway.app import build_state, create_app

from ..conftest import ORIGIN, make_config
from .oauth import list_tools_request, mcp_post

METADATA_URL = f"{ORIGIN}/.well-known/oauth-protected-resource/mcp"


@pytest.mark.parametrize(
    "path", ["/.well-known/oauth-protected-resource/mcp", "/.well-known/oauth-protected-resource"]
)
def test_the_protected_resource_names_mcp_and_this_issuer(client: TestClient, path: str) -> None:
    answer = client.get(path)
    assert answer.status_code == 200
    assert answer.json() == {
        "resource": f"{ORIGIN}/mcp",
        "authorization_servers": [ORIGIN],
        "scopes_supported": ["sidecode"],
        "bearer_methods_supported": ["header"],
        "resource_name": "SideCode",
    }


def test_the_authorization_server_document(client: TestClient) -> None:
    document = client.get("/.well-known/oauth-authorization-server").json()
    assert document["issuer"] == ORIGIN
    assert document["authorization_endpoint"] == f"{ORIGIN}/connect"
    assert document["token_endpoint"] == f"{ORIGIN}/oauth/token"
    assert document["registration_endpoint"] == f"{ORIGIN}/oauth/register"
    assert document["revocation_endpoint"] == f"{ORIGIN}/oauth/revoke"
    assert document["response_types_supported"] == ["code"]
    assert document["grant_types_supported"] == ["authorization_code", "refresh_token"]
    assert document["code_challenge_methods_supported"] == ["S256"]
    assert document["token_endpoint_auth_methods_supported"] == ["none"]
    assert document["scopes_supported"] == ["sidecode"]
    assert document["client_id_metadata_document_supported"] is True
    assert document["authorization_response_iss_parameter_supported"] is True


def test_no_token_is_a_challenge_without_an_error(client: TestClient) -> None:
    answer = mcp_post(client, None, list_tools_request())
    assert answer.status_code == 401
    assert answer.headers["www-authenticate"] == f'Bearer resource_metadata="{METADATA_URL}"'


@pytest.mark.parametrize("token", ["nonsense", "sco_at_" + "x" * 43])
def test_a_bad_token_is_a_challenge_with_invalid_token(client: TestClient, token: str) -> None:
    answer = mcp_post(client, token, list_tools_request())
    assert answer.status_code == 401
    assert answer.headers["www-authenticate"] == (
        f'Bearer resource_metadata="{METADATA_URL}", error="invalid_token"'
    )


@pytest.mark.parametrize(
    "path",
    ["/mcp/", "/mcp/anything", "/oauth/unknown", "/.well-known/oauth-authorization-server/x"],
)
def test_the_web_app_never_answers_connector_paths(
    client: TestClient, tmp_path: Path, path: str
) -> None:
    dist = tmp_path / "web-dist"
    dist.mkdir(exist_ok=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>", encoding="utf-8")
    answer = client.get(path)
    assert answer.status_code == 404
    assert "text/html" not in answer.headers["content-type"]


def test_the_connection_page_is_the_web_app(client: TestClient, tmp_path: Path) -> None:
    dist = tmp_path / "web-dist"
    dist.mkdir(exist_ok=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>", encoding="utf-8")
    answer = client.get("/connect?client_id=x")
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/mcp"),
        ("GET", "/mcp"),
        ("POST", "/oauth/token"),
        ("POST", "/oauth/register"),
        ("POST", "/oauth/revoke"),
        ("GET", "/api/connect/request"),
        ("POST", "/api/connect/decision"),
        ("GET", "/api/connected-apps"),
        ("DELETE", "/api/connected-apps/abc"),
        ("POST", "/api/connected-apps/tokens"),
        ("GET", "/.well-known/oauth-protected-resource"),
        ("GET", "/.well-known/oauth-protected-resource/mcp"),
        ("GET", "/.well-known/oauth-authorization-server"),
    ],
)
def test_switched_off_every_connector_path_is_not_found(
    tmp_path: Path, method: str, path: str
) -> None:
    state = build_state(replace(make_config(tmp_path), mcp_enabled=False))
    with TestClient(create_app(state)) as client:
        answer = client.request(method, path)
        assert not hasattr(client.app.state, "mcp")  # type: ignore[attr-defined]
    assert answer.status_code == 404
    if path.startswith("/api/"):
        assert answer.json()["ok"] is False
        assert answer.json()["error"]["code"] == "not_found"
    else:
        assert answer.json() == {"error": "not_found"}


def test_the_setting_reads_true_false_and_refuses_anything_else(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from rc_gateway.config import ConfigError, load_config

    monkeypatch.setenv("PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("RC_PASSWORD", "x" * 16)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("WEB_PUSH_CONTACT", raising=False)
    for raw, expected in (("", True), ("true", True), ("false", False), ("0", False)):
        monkeypatch.setenv("MCP_ENABLED", raw)
        assert load_config(load_env_file=False).mcp_enabled is expected
    monkeypatch.setenv("MCP_ENABLED", "maybe")
    with pytest.raises(ConfigError):
        load_config(load_env_file=False)


@pytest.mark.parametrize("method", ["GET", "DELETE", "PUT", "PATCH", "OPTIONS"])
def test_mcp_takes_post_only(client: TestClient, method: str) -> None:
    answer = client.request(method, "/mcp")
    assert answer.status_code == 405
    assert answer.headers["allow"] == "POST"
