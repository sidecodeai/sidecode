"""Settings, Connected apps: the account's grants, its access tokens, and Disconnect (A71).

Session credentials only: the web app's cookie (with the Origin rule for a change) or a session
bearer; a connector token is no session.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from ..logging import logger
from ..security import Credential, require_user, state_of
from . import access_keys
from .grant_rows import KIND_TOKEN, GrantRecord
from .http import json_body
from .limits import DECISION_BODY_BYTES

log = logger("rc_gateway.mcp.apps")
router = APIRouter()

NO_STORE = {"Cache-Control": "no-store"}


def app_view(grant: GrantRecord) -> dict[str, object]:
    token = grant.kind == KIND_TOKEN
    return {
        "id": grant.id,
        "kind": grant.kind,
        "name": grant.client_name,
        "host": None if token else grant.client_host,
        "verified": grant.verified,
        "created_at": _ms(grant.created_at),
        "last_used_at": _ms(grant.last_used_at),
        "expires_at": _ms(grant.expires_at),
    }


@router.get("/api/connected-apps")
async def list_apps(
    request: Request, credential: Credential = Depends(require_user)
) -> JSONResponse:
    grants = await state_of(request).grants.list_for(credential.username)
    return JSONResponse({"apps": [app_view(grant) for grant in grants]}, headers=NO_STORE)


@router.post("/api/connected-apps/tokens")
async def create_token(
    request: Request, credential: Credential = Depends(require_user)
) -> JSONResponse:
    body = await json_body(request, DECISION_BODY_BYTES)
    name = None if body is None else access_keys.key_name(body.get("name"))
    if name is None:
        raise HTTPException(status_code=400, detail={"code": "bad_request"})
    made = await access_keys.create(state_of(request).grants, credential.username, name)
    if made is None:
        raise HTTPException(
            status_code=409, detail={"code": "conflict", "message": access_keys.TOO_MANY}
        )
    grant, token = made
    log.info("access token created", username=credential.username)
    return JSONResponse(
        {
            "id": grant.id,
            "name": grant.client_name,
            "token": token,
            "expires_at": _ms(grant.expires_at),
            "created_at": _ms(grant.created_at),
        },
        status_code=201,
        headers=NO_STORE,
    )


@router.delete("/api/connected-apps/{app_id}")
async def disconnect(
    app_id: str, request: Request, credential: Credential = Depends(require_user)
) -> Response:
    if not await state_of(request).grants.delete(credential.username, app_id):
        raise HTTPException(status_code=404, detail={"code": "not_found"})
    log.info("connected app disconnected", username=credential.username)
    return Response(status_code=204, headers=NO_STORE)


def _ms(seconds: int | None) -> int | None:
    return None if seconds is None else seconds * 1000
