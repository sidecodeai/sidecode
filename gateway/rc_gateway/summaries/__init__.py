"""Summaries of projects for the person's connected apps (A74).

A project is a folder, and its summary says where the open sessions that work in it stand. The
gateway keeps one summary per open session, made by a language model from the conversation, which
the gateway reads from the computer itself, and combines them into the project's overview. Only an
app's call to ``get_project_summary`` (``mcp/tools/projects.py``) starts any of it, a session that
said nothing since is not read again, and one that went on is read from where its summary ends.

Who may have summaries, and on whose model, is the task board's kind of policy
(``board/policy.py``): a self-hosted gateway uses the operator's polish provider with a model of its
own, ``SUMMARY_MODEL``, and a gateway that bills its model calls passes a policy of its own. This
package imports none of it. A summary goes with its session, its computer and its account.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from ..board.llm import ChatModel
from ..board.policy import BoardPolicy, OperatorPolicy
from ..logging import logger
from ..state import GatewayState
from .around import Around
from .config import SummaryConfig, load_summary_config
from .limits import MODEL_TIMEOUT_SECONDS
from .service import SummaryService
from .store import STORE_FILE, SummaryStore

__all__ = ["clear_summaries", "mount_summaries"]

log = logger("rc_gateway.summaries")


def mount_summaries(
    state: GatewayState,
    *,
    config: SummaryConfig | None = None,
    policy: BoardPolicy | None = None,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> SummaryService | None:
    """Make project summaries when the feature is configured, under ``policy`` (the operator's if
    none), for the connector to offer; without the connector nobody could ask for one.

    A gateway with a hosted service bills its model calls: without a policy that bills them there
    are no summaries. A state with no such service is a self-hosted one, and makes summaries when
    the polish provider and ``SUMMARY_MODEL`` are both set.
    """
    if not state.config.mcp_enabled:
        return None
    if getattr(state, "paid", None) is not None and policy is None:
        return None
    if policy is None:
        resolved = config if config is not None else load_summary_config()
        polish = state.config.polish
        if not (polish.enabled and resolved.model):
            return None
        policy = OperatorPolicy(
            ChatModel(
                polish.base_url,
                polish.api_key,
                resolved.model,
                feature="summary",
                timeout=MODEL_TIMEOUT_SECONDS,
                max_output_tokens=None,
            )
        )
    service = SummaryService(
        Around(state.hub, state.index, clock, sleep),
        SummaryStore(state.config.db_path(STORE_FILE)),
        policy,
    )
    state.summaries = service
    return service


async def clear_summaries(state: GatewayState) -> None:
    """A gateway that makes no summaries keeps none of an earlier configuration either."""
    path = state.config.db_path(STORE_FILE)
    if not path.exists():
        return
    store = SummaryStore(path)
    removed = await store.clear()
    await store.close()
    if removed:
        log.info("project summaries deleted", sessions=removed)
