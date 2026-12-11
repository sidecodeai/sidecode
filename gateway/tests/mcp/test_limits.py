"""A71 Addendum 5: limits one tenant cannot exhaust for the others."""

from __future__ import annotations

from fastapi.testclient import TestClient

from rc_gateway.ratelimit import EvictingLimiter, address_bucket


def test_a_full_table_forgets_its_stalest_key_instead_of_refusing() -> None:
    limiter = EvictingLimiter(window=60.0, max_per_key=2, max_keys=3)
    for key, moment in (("a", 1.0), ("b", 2.0), ("c", 3.0)):
        assert not limiter.limited(key, now=moment)
    assert not limiter.limited("d", now=4.0)
    assert "a" not in limiter._attempts
    assert not limiter.limited("e", now=5.0)
    assert not limiter.limited("e", now=5.1)
    assert limiter.limited("e", now=5.2)


def test_the_key_forgotten_is_the_one_whose_latest_attempt_is_oldest() -> None:
    limiter = EvictingLimiter(window=60.0, max_per_key=5, max_keys=3)
    for key, moment in (("a", 1.0), ("b", 2.0), ("c", 3.0), ("a", 4.0)):
        assert not limiter.limited(key, now=moment)
    assert not limiter.limited("d", now=5.0)
    assert list(limiter._attempts) == ["c", "a", "d"]
    assert not limiter.limited("e", now=6.0)
    assert list(limiter._attempts) == ["a", "d", "e"]


def test_a_refused_attempt_does_not_make_a_key_recent() -> None:
    limiter = EvictingLimiter(window=60.0, max_per_key=1, max_keys=2)
    assert not limiter.limited("a", now=1.0)
    assert not limiter.limited("b", now=2.0)
    assert limiter.limited("a", now=3.0)
    assert not limiter.limited("c", now=4.0)
    assert list(limiter._attempts) == ["b", "c"]


def test_an_ipv6_address_counts_by_its_64() -> None:
    assert address_bucket("2001:db8:1:2:aaaa::1") == address_bucket("2001:db8:1:2:bbbb::9")
    assert address_bucket("2001:db8:1:3::1") != address_bucket("2001:db8:1:2::1")
    assert address_bucket("::ffff:192.0.2.7") == "192.0.2.7"
    limiter = EvictingLimiter(window=60.0, max_per_key=1, key=address_bucket)
    assert not limiter.limited("2001:db8:1:2::1")
    assert limiter.limited("2001:db8:1:2::ffff")
    assert not limiter.limited("2001:db8:1:3::1")


def test_every_connector_limiter_evicts_and_keys_addresses_by_64(client: TestClient) -> None:
    connector = client.app.state.mcp  # type: ignore[attr-defined]
    by_address = (
        connector.registration_limiter,
        connector.address_token_limiter,
        connector.revocation_limiter,
    )
    by_key = (
        connector.grant_token_limiter,
        connector.request_limiter,
        connector.decision_limiter,
        connector.endpoint.limiter,
    )
    assert all(isinstance(item, EvictingLimiter) for item in (*by_address, *by_key))
    assert all(item.key is address_bucket for item in by_address)
    assert all(item.key is str for item in by_key)
