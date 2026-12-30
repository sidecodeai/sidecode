"""An account's permission for an AI feature holds for the provider it was given to (A65).

An account turns on its task board (A62) or its suggested replies (A83) after an app has named the
provider its conversations go to. The preference store records that name for each of the two, and a
gateway that starts under another one, an unset name on either side included, turns the permission
off for every account the way the account itself would: the preference is written, and the account's
apps and devices are told. Each person then decides again, under the new name. This runs whether or
not the gateway offers the feature, and before it serves anyone.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from .state import GatewayState


async def renew_permission(
    state: GatewayState,
    permission: str,
    provider: str,
    *,
    then: Callable[[], Awaitable[None]] | None = None,
) -> int | None:
    """Turn ``permission`` off for every account when it was given to another provider.

    ``then`` does what else has to go with it. Returns how many accounts had it on, or ``None``
    when ``provider`` is the one recorded and nothing changed.
    """
    preferences = state.preference_store
    if await preferences.permitted_provider(permission) == provider:
        return None
    accounts = await preferences.accounts_permitting(permission)
    for username in accounts:
        before = await preferences.get(username)
        after = await preferences.patch(username, {permission: False})
        await state.publish_preferences(username, before, after)
    if then is not None:
        await then()
    # Recorded last: a start that stops half-way turns the rest off the next time.
    await preferences.record_provider(permission, provider)
    return len(accounts)
