"""Redirect URIs: which may be registered, how one matches, and how a reply is added (A71).

A redirect URI is https, or http on a loopback host (RFC 8252), that every parser reads alike; a
client's list may hold others, which are ignored (Addendum 2). The one used must be usable itself
and match a usable registered one exactly, except that a loopback URI matches with any port, since
a native client listens wherever it can (Addendum 5).
"""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .limits import MAX_URI_CHARS

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def allowed(uri: object) -> bool:
    """https, or http on a loopback host, written so that every parser reads the same host.

    Refused (Addendum 5): userinfo, a backslash anywhere (a browser ends an http authority at one,
    so ``http://evil.example\\@127.0.0.1/`` goes to evil.example), a fragment, whitespace,
    control or non-ASCII characters, and anything that does not come back unchanged from the
    parser.
    """
    if not isinstance(uri, str) or not uri or len(uri) > MAX_URI_CHARS or not uri.isascii():
        return False
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in uri):
        return False
    if "\\" in uri or "#" in uri:
        return False
    try:
        parts = urlsplit(uri)
        port = parts.port
    except ValueError:
        return False
    if "@" in parts.netloc or not parts.hostname or urlunsplit(parts) != uri:
        return False
    if parts.scheme == "https":
        return True
    return parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS and port != 0


def usable(value: object) -> tuple[str, ...]:
    """The entries of a client's ``redirect_uris`` this gateway can use; the rest are ignored, as
    a client may list URIs for other platforms (``cursor://…``)."""
    if not isinstance(value, list):
        return ()
    return tuple(str(uri) for uri in value if allowed(uri))


def matches(registered: tuple[str, ...], given: str) -> bool:
    """Whether ``given`` is usable itself and one of the client's usable URIs."""
    if not allowed(given):
        return False
    if given in registered:
        return True
    if not _loopback(given):
        return False
    return any(
        _loopback(item) and _without_port(item) == _without_port(given) for item in registered
    )


def host_of(uri: str) -> str:
    """The host a person is shown for a client: the hostname, without port or path."""
    try:
        return urlsplit(uri).hostname or ""
    except ValueError:
        return ""


def with_params(uri: str, params: dict[str, str]) -> str:
    """``uri`` with ``params`` added to its query, keeping what the query already held."""
    parts = urlsplit(uri)
    query = parse_qsl(parts.query, keep_blank_values=True) + list(params.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def _loopback(uri: str) -> bool:
    try:
        parts = urlsplit(uri)
    except ValueError:
        return False
    return parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS


def _without_port(uri: str) -> tuple[str, str, str, str]:
    parts = urlsplit(uri)
    return parts.scheme, parts.hostname or "", parts.path, parts.query
