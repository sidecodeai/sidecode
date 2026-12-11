"""The connection page's API: ``/api/connect/request`` and ``/api/connect/decision`` (A71).

Both take a session (the web app's cookie, with the Origin rule for the decision, or a session
bearer); a connector token is no session. An invalid client or redirect URI is answered 400 for the
page to show and is never redirected to. Each account may load 30 requests and make 10 decisions a
minute (Addendum 5).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from ..logging import logger
from ..security import Credential, require_user, state_of
from .authorize import PARAMETERS, ErrorRedirect
from .clients import ClientError
from .connector import connector_of
from .http import NO_STORE, json_body, oauth_error
from .limits import DECISION_BODY_BYTES

log = logger("rc_gateway.mcp.connect")
router = APIRouter()

INVALID_TICKET = "the connection request is not valid; start again from the app"


@router.get("/api/connect/request")
async def connect_request(
    request: Request, credential: Credential = Depends(require_user)
) -> JSONResponse:
    connector = connector_of(request)
    if connector.request_limiter.limited(credential.username):
        raise HTTPException(status_code=429, detail={"code": "too_many_requests"})
    query = {name: request.query_params.getlist(name) for name in PARAMETERS}
    try:
        outcome = await connector.authorizer.check(query, credential.username)
    except ClientError as exc:
        return oauth_error("invalid_request", str(exc))
    if isinstance(outcome, ErrorRedirect):
        return JSONResponse({"redirect": outcome.location}, headers=NO_STORE)
    account = await state_of(request).users.get(credential.username)
    label = credential.username if account is None else await connector.account_label(account)
    return JSONResponse(
        {
            "request": connector.tickets.issue(outcome),
            "client": {
                "name": outcome.client_name,
                "host": outcome.client_host,
                "verified": outcome.verified,
            },
            "account": label,
        },
        headers=NO_STORE,
    )


@router.post("/api/connect/decision")
async def connect_decision(
    request: Request, credential: Credential = Depends(require_user)
) -> JSONResponse:
    connector = connector_of(request)
    if connector.decision_limiter.limited(credential.username):
        raise HTTPException(status_code=429, detail={"code": "too_many_requests"})
    body = await json_body(request, DECISION_BODY_BYTES)
    allow = None if body is None else body.get("allow")
    if body is None or not isinstance(allow, bool):
        return oauth_error("invalid_request", "the body must be {request, allow}")
    authorize = connector.tickets.redeem(body.get("request"), credential.username)
    if authorize is None:
        return oauth_error("invalid_request", INVALID_TICKET)
    if allow:
        location = await connector.authorizer.allow(authorize)
    else:
        location = connector.authorizer.deny(authorize)
    log.info(
        "connected app decision",
        username=credential.username,
        client_host=authorize.client_host,
        allowed=allow,
    )
    return JSONResponse({"redirect": location}, headers=NO_STORE)
