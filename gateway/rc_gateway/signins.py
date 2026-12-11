"""Signing an account out of everything at once (A24, A71).

Every path that revokes all of an account's sign-ins (disabling it, deleting it) also revokes every
app connected to it through MCP. Signing out of one web session and changing the password do
neither.
"""

from __future__ import annotations

from .logging import logger
from .state import GatewayState

log = logger("rc_gateway.signins")


async def revoke_sign_ins(state: GatewayState, username: str) -> None:
    """Revoke the account's login sessions and all of its connected apps."""
    await state.sessions.revoke_for_user(username)
    apps = await state.grants.delete_for(username)
    if apps:
        log.info("revoked every connected app of an account", apps=apps)
