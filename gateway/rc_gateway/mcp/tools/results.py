"""Tool results: ``structuredContent`` plus the same JSON as text, bounded (A71).

The JSON is kept to half of the 100,000 characters a result may hold, since the text repeats the
structured content. A result over that loses list items (the oldest messages first, otherwise the
last rows) and says so with ``truncated``.
"""

from __future__ import annotations

import copy
import json
from typing import Any

import mcp_types as types

from ...live.digest import UNTRUSTED_NOTICE

MAX_RESULT_CHARS = 100_000
MAX_JSON_CHARS = MAX_RESULT_CHARS // 2
#: Where a result's lists are, and whether to drop from the front (oldest first) or the back.
SHRINKABLE = (
    (("untrusted", "messages"), True),
    (("sessions",), False),
    (("computers",), False),
    (("untrusted", "entries"), False),
    (("untrusted", "recent"), False),
    (("untrusted", "pending"), False),
)


def success(payload: dict[str, Any]) -> types.CallToolResult:
    fitted = fit(payload)
    return types.CallToolResult(
        content=[types.TextContent(text=_dumps(fitted))], structured_content=fitted
    )


def failure(sentence: str, *, untrusted: str | None = None) -> types.CallToolResult:
    """One sentence; a computer's own refusal message also goes under ``untrusted``."""
    if untrusted is None:
        return types.CallToolResult(content=[types.TextContent(text=sentence)], is_error=True)
    return types.CallToolResult(
        content=[types.TextContent(text=sentence)],
        structured_content={"untrusted": {"message": untrusted}, "notice": UNTRUSTED_NOTICE},
        is_error=True,
    )


def fit(payload: dict[str, Any]) -> dict[str, Any]:
    if len(_dumps(payload)) <= MAX_JSON_CHARS:
        return payload
    fitted = copy.deepcopy(payload)
    while len(_dumps(fitted)) > MAX_JSON_CHARS:
        items = _first_nonempty(fitted)
        if items is None:
            return {"truncated": True, "error": "The result was too large to return."}
        items[0].pop(0 if items[1] else -1)
        fitted["truncated"] = True
    return fitted


def _first_nonempty(payload: dict[str, Any]) -> tuple[list[Any], bool] | None:
    for path, front in SHRINKABLE:
        node: Any = payload
        for key in path:
            node = node.get(key) if isinstance(node, dict) else None
        if isinstance(node, list) and node:
            return node, front
    return None


def _dumps(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
