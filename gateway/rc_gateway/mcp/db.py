"""The connector's tables live in ``auth.sqlite3``, beside the login sessions (A71)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS mcp_grants (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        client_id TEXT NOT NULL,
        client_name TEXT NOT NULL,
        client_host TEXT NOT NULL,
        verified INTEGER NOT NULL,
        consent_version INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        last_used_at INTEGER,
        kind TEXT NOT NULL,
        expires_at INTEGER,
        UNIQUE(username, client_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mcp_tokens (
        token_hash TEXT PRIMARY KEY,
        grant_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        family TEXT NOT NULL,
        expires_at INTEGER NOT NULL,
        rotated_at INTEGER,
        created_at INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS mcp_tokens_grant_idx ON mcp_tokens(grant_id)",
    "CREATE INDEX IF NOT EXISTS mcp_tokens_family_idx ON mcp_tokens(family)",
)


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=10000")
    return connection


def initialize(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        for statement in SCHEMA:
            connection.execute(statement)
    path.chmod(0o600)
