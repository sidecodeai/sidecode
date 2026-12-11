"""``/oauth/register``, ``/oauth/token`` and ``/oauth/revoke`` (RFC 7591, 6749, 7009; A71)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from ..logging import logger
from ..security import client_ip, state_of
from .clients import RegistrationError, registration_view
from .connector import connector_of
from .http import NO_STORE, form_body, json_body, oauth_error, too_many
from .issuer import TokenError
from .limits import FORM_BODY_BYTES, REGISTRATION_BODY_BYTES

log = logger("rc_gateway.mcp.oauth")
router = APIRouter()


@router.post("/oauth/register")
async def register(request: Request) -> JSONResponse:
    connector = connector_of(request)
    if connector.registration_limiter.limited(_address(request)):
        log.warning("client registration rate limited")
        return too_many()
    body = await json_body(request, REGISTRATION_BODY_BYTES)
    if body is None:
        return oauth_error("invalid_client_metadata", "the body must be a JSON object")
    try:
        client = connector.clients.register(body)
    except RegistrationError as exc:
        return oauth_error(exc.error, str(exc))
    return JSONResponse(registration_view(client), status_code=201, headers=NO_STORE)


@router.post("/oauth/token")
async def token(request: Request) -> JSONResponse:
    connector = connector_of(request)
    form = await form_body(request, FORM_BODY_BYTES)
    if await _limited(request, form):
        return too_many()
    if form is None:
        return oauth_error("invalid_request", "the body must be a form with each field once")
    grant_type = form.get("grant_type")
    try:
        if grant_type == "authorization_code":
            issued = await connector.issuer.exchange(form)
        elif grant_type == "refresh_token":
            issued = await connector.issuer.refresh(form)
        else:
            raise TokenError("unsupported_grant_type", "grant_type is not supported")
    except TokenError as exc:
        log.info("token refused", grant_type=str(grant_type)[:32], error=exc.error)
        return oauth_error(exc.error, exc.description)
    return JSONResponse(issued, headers=NO_STORE)


@router.post("/oauth/revoke")
async def revoke(request: Request) -> Response:
    """Always 200, whether the token was known or not (RFC 7009 2.2)."""
    connector = connector_of(request)
    form = await form_body(request, FORM_BODY_BYTES)
    if form is not None and not connector.revocation_limiter.limited(_address(request)):
        await connector.issuer.revoke(form)
    return Response(status_code=200, headers=NO_STORE)


async def _limited(request: Request, form: dict[str, str] | None) -> bool:
    """Counted against the grant a live code or known refresh token names, else the address."""
    connector = connector_of(request)
    grant_id = None if form is None else await connector.issuer.subject(form)
    if grant_id is not None:
        return connector.grant_token_limiter.limited(grant_id)
    return connector.address_token_limiter.limited(_address(request))


def _address(request: Request) -> str:
    return client_ip(request, state_of(request))
