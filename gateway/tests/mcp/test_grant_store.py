"""A71: what the grant store keeps, for how long, and what a rotation leaves behind."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from rc_gateway.mcp.grant_rows import KIND_TOKEN
from rc_gateway.mcp.grant_store import GrantRecord, GrantStore, RotateOutcome, TokenPair
from rc_gateway.mcp.limits import (
    ACCESS_KEY_SECONDS,
    ACCESS_TOKEN_SECONDS,
    GRANT_IDLE_SECONDS,
    REFRESH_TOKEN_SECONDS,
)

NOW = 1_800_000_000


def grant(grant_id: str = "g1", username: str = "admin", client_id: str = "scd_a") -> GrantRecord:
    return GrantRecord(grant_id, username, client_id, "App", "app.example.com", False, 1, NOW, None)


async def stored(tmp_path: Path) -> GrantStore:
    store = GrantStore(tmp_path / "auth.sqlite3")
    await store.replace(grant())
    assert await store.issue("g1", TokenPair("a1", "r1", "f1"), now=NOW)
    return store


async def test_an_access_token_lasts_an_hour(tmp_path: Path) -> None:
    store = await stored(tmp_path)
    assert await store.by_access("a1", now=NOW + ACCESS_TOKEN_SECONDS - 1) is not None
    assert await store.by_access("a1", now=NOW + ACCESS_TOKEN_SECONDS) is None
    assert await store.by_access("r1", now=NOW) is None


async def test_a_refresh_token_expires_after_30_days(tmp_path: Path) -> None:
    store = await stored(tmp_path)
    late = NOW + REFRESH_TOKEN_SECONDS
    outcome, _ = await store.rotate("r1", "scd_a", TokenPair("a2", "r2", ""), now=late)
    assert outcome is RotateOutcome.INVALID


async def test_a_rotation_keeps_the_family_and_marks_the_spent_token(tmp_path: Path) -> None:
    store = await stored(tmp_path)
    outcome, record = await store.rotate("r1", "scd_a", TokenPair("a2", "r2", ""), now=NOW + 5)
    assert outcome is RotateOutcome.ROTATED and record is not None and record.id == "g1"
    await store.revoke_family("f1")
    assert await store.by_access("a2", now=NOW + 6) is None
    again, _ = await store.rotate("r1", "scd_a", TokenPair("a3", "r3", ""), now=NOW + 7)
    assert again is RotateOutcome.INVALID


async def test_a_grant_unused_for_90_days_is_deleted(tmp_path: Path) -> None:
    store = await stored(tmp_path)
    await store.replace(grant("g2", client_id="scd_b"))
    await store.touch("g2", now=NOW + GRANT_IDLE_SECONDS - 100)
    assert await store.prune(now=NOW + GRANT_IDLE_SECONDS + 1) == 1
    assert await store.get("g1") is None
    assert await store.get("g2") is not None


async def test_each_account_has_one_grant_per_client(tmp_path: Path) -> None:
    store = await stored(tmp_path)
    await store.replace(grant("g2"))
    await store.replace(grant("g3", username="bob"))
    assert [item.id for item in await store.list_for("admin")] == ["g2"]
    assert await store.by_access("a1", now=NOW) is None
    assert await store.delete_for("bob") == 1
    assert await store.list_for("bob") == []


def key_grant(grant_id: str, username: str = "admin", now: int = NOW) -> GrantRecord:
    return GrantRecord(
        grant_id,
        username,
        f"token:{grant_id}",
        "Muse",
        "",
        False,
        1,
        now,
        None,
        kind=KIND_TOKEN,
        expires_at=now + ACCESS_KEY_SECONDS,
    )


async def test_an_access_token_lives_90_days_and_then_leaves_the_list(tmp_path: Path) -> None:
    store = GrantStore(tmp_path / "auth.sqlite3")
    assert await store.add_key(key_grant("k1"), "key-hash", limit=10, now=NOW)
    expires = NOW + ACCESS_KEY_SECONDS
    assert (await store.by_access("key-hash", now=expires - 1)) is not None
    assert await store.by_access("key-hash", now=expires) is None
    assert [item.id for item in await store.list_for("admin", now=expires - 1)] == ["k1"]
    assert await store.list_for("admin", now=expires) == []
    assert await store.prune(now=expires) == 1
    assert await store.get("k1") is None


async def test_the_limit_counts_only_live_access_tokens(tmp_path: Path) -> None:
    store = GrantStore(tmp_path / "auth.sqlite3")
    for index in range(2):
        assert await store.add_key(key_grant(f"k{index}"), f"h{index}", limit=2, now=NOW)
    assert not await store.add_key(key_grant("k2"), "h2", limit=2, now=NOW)
    assert await store.add_key(key_grant("k3", "bob"), "h3", limit=2, now=NOW)
    later = NOW + ACCESS_KEY_SECONDS
    assert await store.add_key(key_grant("k4", now=later), "h4", limit=2, now=later)


async def test_a_refresh_token_names_its_grant_for_the_limit(tmp_path: Path) -> None:
    store = await stored(tmp_path)
    assert await store.refresh_grant("r1") == "g1"
    assert await store.refresh_grant("a1") is None
    assert await store.refresh_grant("unknown") is None


async def test_an_account_keeps_its_20_most_recently_used_oauth_grants(tmp_path: Path) -> None:
    store = GrantStore(tmp_path / "auth.sqlite3")
    for index in range(20):
        made = grant(f"g{index}", client_id=f"scd_{index}")
        await store.replace(replace(made, created_at=NOW + index))
    await store.touch("g0", now=NOW + 100)
    assert await store.add_key(key_grant("k1"), "key", limit=10, now=NOW)
    await store.replace(replace(grant("g20", client_id="scd_20"), created_at=NOW + 50))
    kept = {item.id for item in await store.list_for("admin", now=NOW)}
    assert len(kept) == 21
    assert "g0" in kept and "g20" in kept and "k1" in kept
    assert "g1" not in kept
    await store.replace(grant("other", username="bob", client_id="scd_0"))
    assert len(await store.list_for("admin", now=NOW)) == 21
