"""Suggested replies (A83).

When a session's agent has finished and waits, an app asks what the person may want to answer
(`suggestion.get`), and shows it in grey in the empty message field. The gateway reads the
session's last rounds from the device itself and has a language model name the one reply the
conversation makes plain, which most of the time is none. The account preference ``suggestions`` is
the permission: nothing is read while it is off. Whether a session waits is told without the model,
the same state is asked of the model once, and what comes back is kept in memory alone.

Who may have suggestions, and on whose model, is the task board's kind of policy
(``board/policy.py``): a self-hosted gateway uses the operator's polish provider with a model of its
own, ``SUGGEST_MODEL``, and a gateway that bills its model calls passes a policy of its own. This
package imports none of it. A gateway that starts under a new ``SUGGEST_PROVIDER_NAME`` turns every
account's suggestions off first (``provider.py``, A65).
"""

from __future__ import annotations

import time
from collections.abc import Callable

from ..board.llm import ChatModel
from ..board.policy import BoardPolicy, OperatorPolicy
from ..state import GatewayState
from .config import SuggestionConfig, load_suggestion_config
from .limits import MAX_OUTPUT_TOKENS, MODEL_TIMEOUT_SECONDS
from .provider import renew_suggestion_consent
from .service import SuggestionService

__all__ = ["mount_suggestions", "renew_suggestion_consent"]


def mount_suggestions(
    state: GatewayState,
    *,
    config: SuggestionConfig | None = None,
    policy: BoardPolicy | None = None,
    clock: Callable[[], float] = time.time,
) -> SuggestionService | None:
    """Suggest replies when the feature is configured, under ``policy`` (the operator's if none).

    A gateway with a hosted service bills its model calls: without a policy that bills them there
    are no suggestions. A state with no such service is a self-hosted one, and suggests replies when
    the polish provider and ``SUGGEST_MODEL`` are both set.
    """
    if getattr(state, "paid", None) is not None and policy is None:
        return None
    if policy is None:
        resolved = config if config is not None else load_suggestion_config()
        polish = state.config.polish
        if not (polish.enabled and resolved.model):
            return None
        policy = OperatorPolicy(
            ChatModel(
                polish.base_url,
                polish.api_key,
                resolved.model,
                feature="suggestion",
                timeout=MODEL_TIMEOUT_SECONDS,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
        )
    service = SuggestionService(state.hub, state.index, state.preference_store, policy, clock=clock)
    state.suggestions = service
    state.hub.suggestions = service
    return service
