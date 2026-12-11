"""Reading a tool's arguments, each refusal one sentence naming the argument (A71)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .errors import ToolFailure

Arguments = dict[str, Any]


def required_text(args: Arguments, name: str, *, max_chars: int = 4096) -> str:
    value = optional_text(args, name, max_chars=max_chars)
    if not value:
        raise ToolFailure(f"{name} is required.")
    return value


def optional_text(args: Arguments, name: str, *, max_chars: int = 4096) -> str | None:
    value = args.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ToolFailure(f"{name} must be a string.")
    if len(value) > max_chars:
        raise ToolFailure(f"{name} is longer than {max_chars} characters.")
    return value


def message_text(args: Arguments, name: str, *, max_bytes: int) -> str:
    value = required_text(args, name, max_chars=max_bytes)
    if len(value.encode("utf-8")) > max_bytes:
        raise ToolFailure(f"{name} is longer than {max_bytes // 1024} KiB.")
    return value


def integer(args: Arguments, name: str, *, default: int, low: int, high: int) -> int:
    value = args.get(name, default)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ToolFailure(f"{name} must be a whole number from {low} to {high}.")
    return value


def flag(args: Arguments, name: str, *, default: bool) -> bool:
    value = args.get(name, default)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ToolFailure(f"{name} must be true or false.")
    return value


def choice(args: Arguments, name: str, options: tuple[str, ...], *, default: str) -> str:
    value = args.get(name, default)
    if value is None:
        return default
    if value not in options:
        raise ToolFailure(f"{name} must be one of {', '.join(options)}.")
    return str(value)


def moment_ms(args: Arguments, name: str) -> int | None:
    """An RFC 3339 time as epoch milliseconds."""
    value = args.get(name)
    if value is None:
        return None
    refusal = ToolFailure(f"{name} must be an RFC 3339 time, for example 2026-12-11T09:30:00Z.")
    if not isinstance(value, str):
        raise refusal
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise refusal from exc
    if parsed.tzinfo is None:
        raise refusal
    return int(parsed.timestamp() * 1000)
