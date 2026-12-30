"""The suggested replies' provider by name (A65, A83): a new name asks every account again."""

from __future__ import annotations

from ..ai_permissions import renew_permission
from ..logging import logger
from ..state import GatewayState

log = logger("rc_gateway.suggestions")


async def renew_suggestion_consent(state: GatewayState) -> None:
    """Turn every account's suggestions off when the provider's name is not the one recorded."""
    provider = state.config.provider_names.suggestions
    accounts = await renew_permission(state, "suggestions", provider)
    if accounts is not None:
        log.info("suggested replies turned off for a new provider", accounts=accounts)
