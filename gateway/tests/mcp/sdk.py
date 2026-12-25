"""The MCP SDK's own client against the gateway app, in the test's loop, with no network."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from rc_gateway.app import create_app
from rc_gateway.mcp.grant_store import GrantRecord, TokenPair
from rc_gateway.mcp.tokens import ACCESS_PREFIX, REFRESH_PREFIX, digest, new_secret
from rc_gateway.state import GatewayState

from ..conftest import ORIGIN, PASSWORD


@asynccontextmanager
async def running(state: GatewayState) -> AsyncIterator[FastAPI]:
    app = create_app(state)
    async with app.router.lifespan_context(app):
        yield app


async def grant_token(
    state: GatewayState, username: str = "admin", *, consent_version: int = 1
) -> str:
    """A grant as Allow makes it, and an access token for it, without the OAuth round trip."""
    grant = GrantRecord(
        id=str(uuid.uuid4()),
        username=username,
        client_id="https://client.example.com/oauth/client.json",
        client_name="Example App",
        client_host="client.example.com",
        verified=True,
        consent_version=consent_version,
        created_at=int(time.time()),
        last_used_at=None,
    )
    await state.grants.replace(grant)
    access = new_secret(ACCESS_PREFIX)
    pair = TokenPair(digest(access), digest(new_secret(REFRESH_PREFIX)), uuid.uuid4().hex)
    assert await state.grants.issue(grant.id, pair)
    return access


def http_client(app: FastAPI, token: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app),
        base_url=ORIGIN,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )


@asynccontextmanager
async def mcp_client(app: FastAPI, token: str, mode: str = "legacy") -> AsyncIterator[Client]:
    transport = streamable_http_client(f"{ORIGIN}/mcp", http_client=http_client(app, token))
    async with Client(transport, mode=mode) as client:
        yield client


async def signed_in(app: FastAPI) -> str:
    """The token of the admin's own login, for what the web does."""
    login = {"username": "admin", "password": PASSWORD}
    async with http_client(app, "") as web:
        answer = await web.post("/api/login", json=login, headers={"Origin": ORIGIN})
    return str(answer.json()["token"])


async def call(client: Client, name: str, **arguments: Any) -> Any:
    return await client.call_tool(name, arguments)
