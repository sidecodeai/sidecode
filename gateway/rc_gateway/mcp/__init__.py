"""The SideCode MCP connector (A71): an OAuth 2.1 authorization server on the gateway's accounts,
and an MCP server at ``/mcp`` whose tools read and drive one account's computers and sessions.

It is remote control: nothing billed, no model of the gateway's. One tool is more than that and is
offered only where the gateway makes project summaries (A74, ``summaries/``): a model writes them,
for whom and on whose account the deployment's policy says. ``mount_mcp`` takes the account label
the connection page shows, the username by default. ``MCP_ENABLED=false`` answers every connector
path with 404.
"""

from __future__ import annotations

from fastapi import FastAPI
from starlette.routing import Route

from ..state import GatewayState
from . import apps_routes, connect_routes, disabled_routes, discovery_routes, oauth_routes
from .cimd import MetadataDocuments
from .connector import AccountLabel, McpConnector, username_label

__all__ = ["AccountLabel", "McpConnector", "mount_mcp"]


def mount_mcp(
    app: FastAPI,
    state: GatewayState,
    *,
    account_label: AccountLabel = username_label,
    documents: MetadataDocuments | None = None,
) -> McpConnector | None:
    """Register the connector's routes, ahead of the web app's fallback; None when it is off."""
    if not state.config.mcp_enabled:
        app.include_router(disabled_routes.router)
        return None
    connector = McpConnector(state, account_label=account_label, documents=documents)
    app.state.mcp = connector
    app.include_router(discovery_routes.router)
    app.include_router(oauth_routes.router)
    app.include_router(connect_routes.router)
    app.include_router(apps_routes.router)
    # A plain route, not a mount: a mount answers `/mcp` itself with a redirect to `/mcp/`. Every
    # method reaches the endpoint, which answers all but POST with 405 itself.
    app.router.routes.append(Route("/mcp", connector.endpoint))
    return connector
