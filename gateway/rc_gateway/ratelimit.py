"""Bounded per-IP attempt limiter.

Adapted from cc-remote's ``LoginRateLimiter`` (MIT). Three caps matter: per IP (the actual limit),
per number of tracked IPs and a global attempt ceiling, so a distributed guessing run cannot turn
the limiter itself into unbounded memory. ``EvictingLimiter`` forgets its stalest key when the
table is full instead of refusing a new one, for limits that must not become a lock-out of their
own; ``address_bucket`` counts an IPv6 address by its /64.
"""

from __future__ import annotations

import ipaddress
import time
from collections import OrderedDict, defaultdict
from collections.abc import Callable

WINDOW_SECONDS = 60.0
MAX_PER_IP = 5
MAX_IPS = 4096
MAX_TOTAL_ATTEMPTS = 16384
CLEANUP_INTERVAL = 30.0


class RateLimiter:
    def __init__(
        self,
        *,
        window: float = WINDOW_SECONDS,
        max_per_ip: int = MAX_PER_IP,
        max_ips: int = MAX_IPS,
        max_total_attempts: int = MAX_TOTAL_ATTEMPTS,
        cleanup_interval: float = CLEANUP_INTERVAL,
    ) -> None:
        self.window = window
        self.max_per_ip = max_per_ip
        self.max_ips = max_ips
        self.max_total_attempts = max_total_attempts
        self.cleanup_interval = cleanup_interval
        self._attempts: dict[str, list[float]] = defaultdict(list)
        self._total = 0
        self._last_cleanup = 0.0

    def reset(self) -> None:
        self._attempts.clear()
        self._total = 0
        self._last_cleanup = 0.0

    def _cleanup(self, now: float) -> None:
        cutoff = now - self.window
        total = 0
        for ip in list(self._attempts):
            fresh = [item for item in self._attempts[ip] if item > cutoff]
            if fresh:
                self._attempts[ip] = fresh
                total += len(fresh)
            else:
                del self._attempts[ip]
        self._total = total
        self._last_cleanup = now

    def limited(self, ip: str, *, now: float | None = None) -> bool:
        """Record an attempt and report whether it must be rejected."""
        current = time.time() if now is None else now
        if current - self._last_cleanup >= self.cleanup_interval:
            self._cleanup(current)

        attempts = self._attempts.get(ip)
        if attempts is not None:
            cutoff = current - self.window
            fresh = [item for item in attempts if item > cutoff]
            self._total -= len(attempts) - len(fresh)
            if fresh:
                self._attempts[ip] = fresh
                attempts = fresh
            else:
                del self._attempts[ip]
                attempts = None

        if attempts is not None and len(attempts) >= self.max_per_ip:
            return True
        if attempts is None and len(self._attempts) >= self.max_ips:
            return True
        if self._total >= self.max_total_attempts:
            return True

        if attempts is None:
            attempts = []
            self._attempts[ip] = attempts
        attempts.append(current)
        self._total += 1
        return False


def address_bucket(address: str) -> str:
    """The key an address is counted under: an IPv6 address's /64, any other as it is."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(parsed, ipaddress.IPv6Address):
        if parsed.ipv4_mapped is not None:
            return str(parsed.ipv4_mapped)
        return str(ipaddress.IPv6Network((parsed, 64), strict=False))
    return str(parsed)


class EvictingLimiter(RateLimiter):
    """At most ``max_per_key`` attempts per key in ``window``; a full table forgets the key
    whose latest attempt is oldest rather than refusing a new one.

    The table is kept in the order of each key's latest attempt, so that key is its first and is
    forgotten in constant time.
    """

    def __init__(
        self,
        *,
        window: float,
        max_per_key: int,
        max_keys: int = MAX_IPS,
        key: Callable[[str], str] = str,
    ) -> None:
        super().__init__(
            window=window,
            max_per_ip=max_per_key,
            max_ips=max_keys,
            max_total_attempts=max_keys * max_per_key,
        )
        self.key = key
        self._recency: OrderedDict[str, list[float]] = OrderedDict()
        self._attempts = self._recency

    def limited(self, ip: str, *, now: float | None = None) -> bool:
        bucket = self.key(ip)
        if bucket not in self._recency and len(self._recency) >= self.max_ips:
            _, stalest = self._recency.popitem(last=False)
            self._total -= len(stalest)
        refused = super().limited(bucket, now=now)
        if not refused:
            self._recency.move_to_end(bucket)
        return refused
