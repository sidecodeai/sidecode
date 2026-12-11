"""With ``MCP_ENABLED=false`` every connector path answers 404 (A71, Addendum 1).

The ``/api`` paths answer in the gateway's own error envelope, as every unknown ``/api`` path does;
the OAuth, MCP and discovery paths with ``{"error": "not_found"}``.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

router = APIRouter()

METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
API_PATHS = (
    "/api/connect/{rest:path}",
    "/api/connected-apps",
    "/api/connected-apps/{rest:path}",
)
OTHER_PATHS = (
    "/mcp",
    "/oauth/{rest:path}",
    "/.well-known/oauth-protected-resource",
    "/.well-known/oauth-protected-resource/{rest:path}",
    "/.well-known/oauth-authorization-server",
    "/.well-known/oauth-authorization-server/{rest:path}",
)


async def api_not_found() -> JSONResponse:
    raise HTTPException(status_code=404, detail={"code": "not_found"})


async def not_found() -> JSONResponse:
    return JSONResponse(
        {"error": "not_found"}, status_code=404, headers={"Cache-Control": "no-store"}
    )


for path in API_PATHS:
    router.add_api_route(path, api_not_found, methods=METHODS, include_in_schema=False)
for path in OTHER_PATHS:
    router.add_api_route(path, not_found, methods=METHODS, include_in_schema=False)
