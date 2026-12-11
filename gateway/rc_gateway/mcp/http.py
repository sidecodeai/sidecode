"""Small HTTP helpers shared by the connector's routes (A71)."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qsl

from fastapi import Request
from fastapi.responses import JSONResponse

NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
FORM_TYPE = "application/x-www-form-urlencoded"


def oauth_error(error: str, description: str, status: int = 400) -> JSONResponse:
    """An RFC 6749 error body, which the protocol's own envelope is not."""
    return JSONResponse(
        {"error": error, "error_description": description}, status_code=status, headers=NO_STORE
    )


def too_many() -> JSONResponse:
    response = oauth_error("too_many_requests", "too many requests; try again in a minute", 429)
    response.headers["Retry-After"] = "60"
    return response


async def bounded(request: Request, limit: int) -> bytes | None:
    """The body, or None past ``limit`` bytes."""
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > limit:
            return None
    return bytes(raw)


async def json_body(request: Request, limit: int) -> dict[str, Any] | None:
    raw = await bounded(request, limit)
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


async def form_body(request: Request, limit: int) -> dict[str, str] | None:
    """A form-encoded body with each parameter at most once (RFC 6749 3.2), or None."""
    if not request.headers.get("content-type", "").lower().startswith(FORM_TYPE):
        return None
    raw = await bounded(request, limit)
    if raw is None:
        return None
    try:
        pairs = parse_qsl(raw.decode("utf-8"), keep_blank_values=True)
    except (UnicodeError, ValueError):
        return None
    form = dict(pairs)
    return form if len(form) == len(pairs) else None
