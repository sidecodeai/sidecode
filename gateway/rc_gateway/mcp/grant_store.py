"""Connected apps: one grant per account and client, or per access token, with the hashed tokens
issued under it (A71).

Only a token's SHA-256 is stored. Every token belongs to a grant and to a family, the authorization
code it descends from, so a code used twice can revoke everything issued from it and a refresh token
used after its rotation can revoke the whole grant. Deleting a grant deletes its tokens.
"""

from __future__ import annotations

import asyncio
import sqlite3
from enum import Enum
from pathlib import Path

from . import db
from .grant_rows import (
    ACCESS,
    KEY,
    KIND_OAUTH,
    KIND_TOKEN,
    REFRESH,
    GrantRecord,
    TokenPair,
    delete_grant,
    grant_row,
    insert_grant,
    insert_pair,
    insert_token,
    now_or,
    record,
)
from .limits import GRANT_IDLE_SECONDS, MAX_OAUTH_GRANTS

__all__ = ["GrantRecord", "GrantStore", "RotateOutcome", "TokenPair"]


class RotateOutcome(Enum):
    ROTATED = "rotated"
    INVALID = "invalid"
    #: A refresh token used again after its rotation: the grant is gone.
    REUSED = "reused"


class GrantStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser()
        db.initialize(self.path)

    def _connect(self) -> sqlite3.Connection:
        return db.connect(self.path)

    async def replace(self, grant: GrantRecord) -> None:
        """Store an OAuth ``grant``, deleting the account's earlier grant to the same client with
        its tokens, and its least recently used ones past 20 (Addendum 5)."""
        await asyncio.to_thread(self._replace, grant)

    def _replace(self, grant: GrantRecord) -> None:
        with self._connect() as connection:
            for row in connection.execute(
                "SELECT id FROM mcp_grants WHERE username=? AND client_id=?",
                (grant.username, grant.client_id),
            ).fetchall():
                delete_grant(connection, str(row["id"]))
            insert_grant(connection, grant)
            _keep_recent(connection, grant)

    async def add_key(
        self, grant: GrantRecord, key_hash: str, *, limit: int, now: int | None = None
    ) -> bool:
        """Store an access token's grant and its one token, unless the account already has
        ``limit`` live ones."""
        return await asyncio.to_thread(self._add_key, grant, key_hash, limit, now_or(now))

    def _add_key(self, grant: GrantRecord, key_hash: str, limit: int, now: int) -> bool:
        assert grant.kind == KIND_TOKEN and grant.expires_at is not None
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            live = connection.execute(
                "SELECT COUNT(*) FROM mcp_grants WHERE username=? AND kind=? AND expires_at>?",
                (grant.username, KIND_TOKEN, now),
            ).fetchone()[0]
            if int(live) >= limit:
                return False
            insert_grant(connection, grant)
            insert_token(connection, key_hash, grant.id, KEY, grant.id, grant.expires_at, now)
        return True

    async def issue(self, grant_id: str, pair: TokenPair, *, now: int | None = None) -> bool:
        """Store a token pair under a grant. False when the grant no longer exists."""
        return await asyncio.to_thread(self._issue, grant_id, pair, now_or(now))

    def _issue(self, grant_id: str, pair: TokenPair, now: int) -> bool:
        with self._connect() as connection:
            if grant_row(connection, grant_id) is None:
                return False
            insert_pair(connection, grant_id, pair, now)
        return True

    async def by_access(self, token_hash: str, *, now: int | None = None) -> GrantRecord | None:
        """The grant behind a live access token of either kind."""
        return await asyncio.to_thread(self._by_access, token_hash, now_or(now))

    def _by_access(self, token_hash: str, now: int) -> GrantRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT grant_id FROM mcp_tokens WHERE token_hash=? AND kind IN (?, ?) "
                "AND expires_at>?",
                (token_hash, ACCESS, KEY, now),
            ).fetchone()
            return None if row is None else grant_row(connection, str(row["grant_id"]))

    async def refresh_grant(self, refresh_hash: str) -> str | None:
        """The grant a refresh token was issued under, spent or not: what a token request with it
        is counted against (Addendum 3)."""
        return await asyncio.to_thread(self._refresh_grant, refresh_hash)

    def _refresh_grant(self, refresh_hash: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT grant_id FROM mcp_tokens WHERE token_hash=? AND kind=?",
                (refresh_hash, REFRESH),
            ).fetchone()
        return None if row is None else str(row["grant_id"])

    async def rotate(
        self, refresh_hash: str, client_id: str, pair: TokenPair, *, now: int | None = None
    ) -> tuple[RotateOutcome, GrantRecord | None]:
        """Spend a refresh token for ``pair``, which keeps the spent token's family.

        The spent token stays, marked, until it expires: presented again it revokes the grant.
        """
        return await asyncio.to_thread(self._rotate, refresh_hash, client_id, pair, now_or(now))

    def _rotate(
        self, refresh_hash: str, client_id: str, pair: TokenPair, now: int
    ) -> tuple[RotateOutcome, GrantRecord | None]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT grant_id, family, rotated_at FROM mcp_tokens WHERE token_hash=? AND kind=?",
                (refresh_hash, REFRESH),
            ).fetchone()
            grant = None if row is None else grant_row(connection, str(row["grant_id"]))
            if row is None or grant is None or grant.client_id != client_id:
                return RotateOutcome.INVALID, None
            if row["rotated_at"] is not None:
                delete_grant(connection, grant.id)
                return RotateOutcome.REUSED, None
            spent = connection.execute(
                "UPDATE mcp_tokens SET rotated_at=? WHERE token_hash=? AND rotated_at IS NULL "
                "AND expires_at>?",
                (now, refresh_hash, now),
            )
            if spent.rowcount != 1:
                return RotateOutcome.INVALID, None
            family = str(row["family"])
            insert_pair(
                connection, grant.id, TokenPair(pair.access_hash, pair.refresh_hash, family), now
            )
        return RotateOutcome.ROTATED, grant

    async def revoke_family(self, family: str) -> None:
        """Delete every token issued from one authorization code."""
        await asyncio.to_thread(self._revoke_family, family)

    def _revoke_family(self, family: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM mcp_tokens WHERE family=?", (family,))

    async def revoke_token(self, token_hash: str, client_id: str) -> None:
        """RFC 7009: an access token goes alone; a refresh token takes its grant with it."""
        await asyncio.to_thread(self._revoke_token, token_hash, client_id)

    def _revoke_token(self, token_hash: str, client_id: str) -> None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT grant_id, kind FROM mcp_tokens WHERE token_hash=? AND kind IN (?, ?)",
                (token_hash, ACCESS, REFRESH),
            ).fetchone()
            grant = None if row is None else grant_row(connection, str(row["grant_id"]))
            if row is None or grant is None or grant.client_id != client_id:
                return
            if row["kind"] == REFRESH:
                delete_grant(connection, grant.id)
            else:
                connection.execute("DELETE FROM mcp_tokens WHERE token_hash=?", (token_hash,))

    async def get(self, grant_id: str) -> GrantRecord | None:
        return await asyncio.to_thread(self._get, grant_id)

    def _get(self, grant_id: str) -> GrantRecord | None:
        with self._connect() as connection:
            return grant_row(connection, grant_id)

    async def list_for(self, username: str, *, now: int | None = None) -> list[GrantRecord]:
        """The account's grants, newest first, without access tokens that have expired."""
        return await asyncio.to_thread(self._list_for, username, now_or(now))

    def _list_for(self, username: str, now: int) -> list[GrantRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM mcp_grants WHERE username=? AND (expires_at IS NULL OR "
                "expires_at>?) ORDER BY created_at DESC, id",
                (username, now),
            ).fetchall()
        return [record(row) for row in rows]

    async def delete(self, username: str, grant_id: str) -> bool:
        """Disconnect one of the account's apps or tokens. False when it has no such grant."""
        return await asyncio.to_thread(self._delete, username, grant_id)

    def _delete(self, username: str, grant_id: str) -> bool:
        with self._connect() as connection:
            grant = grant_row(connection, grant_id)
            if grant is None or grant.username != username:
                return False
            delete_grant(connection, grant_id)
        return True

    async def delete_for(self, username: str) -> int:
        """Revoke every grant of an account, access tokens included. Returns how many."""
        return await asyncio.to_thread(self._delete_for, username)

    def _delete_for(self, username: str) -> int:
        with self._connect() as connection:
            ids = [
                str(row["id"])
                for row in connection.execute(
                    "SELECT id FROM mcp_grants WHERE username=?", (username,)
                ).fetchall()
            ]
            for grant_id in ids:
                delete_grant(connection, grant_id)
        return len(ids)

    async def touch(self, grant_id: str, *, now: int | None = None) -> None:
        await asyncio.to_thread(self._touch, grant_id, now_or(now))

    def _touch(self, grant_id: str, now: int) -> None:
        with self._connect() as connection:
            connection.execute("UPDATE mcp_grants SET last_used_at=? WHERE id=?", (now, grant_id))

    async def prune(self, *, now: int | None = None) -> int:
        """Delete expired tokens, expired access tokens' grants and grants unused for 90 days.
        Returns the grants deleted."""
        return await asyncio.to_thread(self._prune, now_or(now))

    def _prune(self, now: int) -> int:
        with self._connect() as connection:
            gone = [
                str(row["id"])
                for row in connection.execute(
                    "SELECT id FROM mcp_grants WHERE COALESCE(last_used_at, created_at)<? "
                    "OR expires_at<=?",
                    (now - GRANT_IDLE_SECONDS, now),
                ).fetchall()
            ]
            for grant_id in gone:
                delete_grant(connection, grant_id)
            connection.execute("DELETE FROM mcp_tokens WHERE expires_at<=?", (now,))
        return len(gone)


def _keep_recent(connection: sqlite3.Connection, grant: GrantRecord) -> None:
    """Keep the account's ``MAX_OAUTH_GRANTS`` most recently used OAuth grants, ``grant`` first."""
    others = connection.execute(
        "SELECT id FROM mcp_grants WHERE username=? AND kind=? AND id<>? "
        "ORDER BY COALESCE(last_used_at, created_at) DESC, created_at DESC, id",
        (grant.username, KIND_OAUTH, grant.id),
    ).fetchall()
    for row in others[MAX_OAUTH_GRANTS - 1 :]:
        delete_grant(connection, str(row["id"]))
