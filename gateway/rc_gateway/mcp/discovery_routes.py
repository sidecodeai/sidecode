"""The OAuth discovery documents (RFC 9728 and RFC 8414, A71). The issuer is ``PUBLIC_ORIGIN``."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..security import state_of
from .limits import SCOPE

router = APIRouter()

CACHE = {"Cache-Control": "public, max-age=300"}


def protected_resource(origin: str) -> dict[str, Any]:
    return {
        "resource": f"{origin}/mcp",
        "authorization_servers": [origin],
        "scopes_supported": [SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_name": "SideCode",
    }


def authorization_server(origin: str) -> dict[str, Any]:
    return {
        "issuer": origin,
        "authorization_endpoint": f"{origin}/connect",
        "token_endpoint": f"{origin}/oauth/token",
        "registration_endpoint": f"{origin}/oauth/register",
        "revocation_endpoint": f"{origin}/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": [SCOPE],
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
    }


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def resource_metadata(request: Request) -> JSONResponse:
    return JSONResponse(protected_resource(state_of(request).config.public_origin), headers=CACHE)


@router.get("/.well-known/oauth-authorization-server")
async def server_metadata(request: Request) -> JSONResponse:
    return JSONResponse(authorization_server(state_of(request).config.public_origin), headers=CACHE)
