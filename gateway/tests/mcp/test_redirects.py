"""A71 Addendum 5: a redirect URI is usable only when every parser reads it alike."""

from __future__ import annotations

import pytest

from rc_gateway.mcp.redirects import allowed, matches, usable

LOOPBACK = ("http://127.0.0.1/callback",)


@pytest.mark.parametrize(
    "uri",
    [
        "https://claude.ai/api/mcp/auth_callback",
        "https://client.example.com/cb?x=1",
        "http://127.0.0.1:5555/callback",
        "http://localhost/callback",
        "http://[::1]:8080/callback",
    ],
)
def test_usable(uri: str) -> None:
    assert allowed(uri)


@pytest.mark.parametrize(
    "uri",
    [
        "http://evil.example\\@127.0.0.1:5555/callback",
        "https://evil.example\\.client.example.com/cb",
        "https://user@client.example.com/cb",
        "https://client.example.com/cb#x",
        "https://client.example.com/c b",
        "https://client.example.com/cb\t",
        "https://exämple.com/cb",
        "HTTPS://client.example.com/cb",
        "https://client.example.com/cb?",
        "http://evil.example.com/cb",
        "cursor://anysphere.cursor-mcp/oauth/callback",
        "http://127.0.0.1:0/cb",
    ],
)
def test_unusable(uri: str) -> None:
    assert not allowed(uri)
    assert usable([uri]) == ()


def test_the_review_probe_does_not_match_a_loopback_entry() -> None:
    assert not matches(LOOPBACK, "http://evil.example\\@127.0.0.1:5555/callback")
    assert matches(LOOPBACK, "http://127.0.0.1:5555/callback")
