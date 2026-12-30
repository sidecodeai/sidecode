"""The task board's provider by name (A65): a new name asks every account again.

A gateway that starts under another ``BOARD_PROVIDER_NAME`` turns every account's task board off
the way the account itself would (``ai_permissions.py``), which deletes its boards. Then every board
left in the store goes too, such as one an account kept after turning its board off while no board
service ran. This runs before the boards are followed again.
"""

from __future__ import annotations

from functools import partial

from ..ai_permissions import renew_permission
from ..logging import logger
from ..state import GatewayState
from .store import STORE_FILE, BoardStore

log = logger("rc_gateway.board")


async def renew_board_consent(state: GatewayState) -> None:
    """Turn every account's task board off when the provider's name is not the one recorded."""
    provider = state.config.provider_names.board
    accounts = await renew_permission(
        state, "task_board", provider, then=partial(_delete_boards, state)
    )
    if accounts is not None:
        log.info("task boards turned off for a new provider", accounts=accounts)


async def _delete_boards(state: GatewayState) -> None:
    path = state.config.db_path(STORE_FILE)
    if path.exists():
        await BoardStore(path).clear()
