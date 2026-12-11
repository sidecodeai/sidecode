"""Cleaning what devices and agents wrote before a client reads it (A71)."""

from __future__ import annotations

import time
from datetime import UTC, datetime


def line(value: object, limit: int) -> str:
    """One line of printable text, at most ``limit`` characters."""
    kept = "".join(char if char.isprintable() else " " for char in str(value or ""))
    return _capped(" ".join(kept.split()), limit)


def block(value: object, limit: int) -> str:
    """Printable text that keeps its line breaks and tabs, at most ``limit`` characters."""
    kept = "".join(
        char if char.isprintable() or char in "\n\t" else "" for char in str(value or "")
    )
    return _capped(kept.strip(), limit)


def iso(milliseconds: object) -> str | None:
    """An epoch-millisecond timestamp as RFC 3339 in UTC, or None."""
    if isinstance(milliseconds, bool) or not isinstance(milliseconds, int | float):
        return None
    moment = datetime.fromtimestamp(milliseconds / 1000, UTC)
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def iso_seconds(seconds: int | None) -> str | None:
    return None if seconds is None else iso(seconds * 1000)


def now_ms() -> int:
    return int(time.time() * 1000)


def _capped(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
