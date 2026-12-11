"""The rows behind connected apps: grants of two kinds and the hashed tokens under them (A71).

A grant of kind ``oauth`` is what Allow on the connection page makes; its tokens are access and
refresh pairs, each in the family of the authorization code it descends from. A grant of kind
``token`` is an access token a person made for an assistant that takes a static key (Addendum 2):
one ``key`` row in its own family, expiring with the grant.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass

from .limits import ACCESS_TOKEN_SECONDS, REFRESH_TOKEN_SECONDS

KIND_OAUTH = "oauth"
KIND_TOKEN = "token"
#: Token rows.
ACCESS = "access"
REFRESH = "refresh"
KEY = "key"


@dataclass(frozen=True)
class GrantRecord:
    id: str
    username: str
    client_id: str
    client_name: str
    client_host: str
    verified: bool
    consent_version: int
    created_at: int
    last_used_at: int | None
    kind: str = KIND_OAUTH
    #: When an access token stops working; None for an OAuth grant, whose tokens rotate.
    expires_at: int | None = None


@dataclass(frozen=True)
class TokenPair:
    """The hashes of a new access and refresh token, and the family both belong to."""

    access_hash: str
    refresh_hash: str
    family: str


def insert_grant(connection: sqlite3.Connection, grant: GrantRecord) -> None:
    connection.execute(
        "INSERT INTO mcp_grants(id, username, client_id, client_name, client_host, verified, "
        "consent_version, created_at, last_used_at, kind, expires_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)",
        (
            grant.id,
            grant.username,
            grant.client_id,
            grant.client_name,
            grant.client_host,
            1 if grant.verified else 0,
            grant.consent_version,
            grant.created_at,
            grant.kind,
            grant.expires_at,
        ),
    )


def insert_token(
    connection: sqlite3.Connection,
    token_hash: str,
    grant_id: str,
    kind: str,
    family: str,
    expires_at: int,
    now: int,
) -> None:
    connection.execute(
        "INSERT INTO mcp_tokens(token_hash, grant_id, kind, family, expires_at, rotated_at, "
        "created_at) VALUES (?, ?, ?, ?, ?, NULL, ?)",
        (token_hash, grant_id, kind, family, expires_at, now),
    )


def insert_pair(connection: sqlite3.Connection, grant_id: str, pair: TokenPair, now: int) -> None:
    for token_hash, kind, lifetime in (
        (pair.access_hash, ACCESS, ACCESS_TOKEN_SECONDS),
        (pair.refresh_hash, REFRESH, REFRESH_TOKEN_SECONDS),
    ):
        insert_token(connection, token_hash, grant_id, kind, pair.family, now + lifetime, now)


def delete_grant(connection: sqlite3.Connection, grant_id: str) -> None:
    connection.execute("DELETE FROM mcp_tokens WHERE grant_id=?", (grant_id,))
    connection.execute("DELETE FROM mcp_grants WHERE id=?", (grant_id,))


def grant_row(connection: sqlite3.Connection, grant_id: str) -> GrantRecord | None:
    row = connection.execute("SELECT * FROM mcp_grants WHERE id=?", (grant_id,)).fetchone()
    return None if row is None else record(row)


def record(row: sqlite3.Row) -> GrantRecord:
    last_used, expires = row["last_used_at"], row["expires_at"]
    return GrantRecord(
        id=str(row["id"]),
        username=str(row["username"]),
        client_id=str(row["client_id"]),
        client_name=str(row["client_name"]),
        client_host=str(row["client_host"]),
        verified=bool(row["verified"]),
        consent_version=int(row["consent_version"]),
        created_at=int(row["created_at"]),
        last_used_at=None if last_used is None else int(last_used),
        kind=str(row["kind"]),
        expires_at=None if expires is None else int(expires),
    )


def now_or(value: int | None) -> int:
    return int(time.time()) if value is None else value
