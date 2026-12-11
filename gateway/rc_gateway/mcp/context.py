"""Who the current ``/mcp`` request acts for, set by the endpoint and read by the tools (A71)."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Caller:
    grant_id: str
    username: str
    consent_version: int


current_caller: ContextVar[Caller | None] = ContextVar("mcp_caller", default=None)
