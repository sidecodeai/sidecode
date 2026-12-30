"""What an installed Claude Code says of itself before any prompt: its models and its commands.

Both are in its answer to an `initialize` request. The question costs no model call, starts no turn
and writes no session, and asked as below it runs none of the person's hooks and starts none of
their MCP servers.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from ...child_env import sanitized_child_env
from ...helper_process import run_helper
from ...jsontext import as_object

ASK_TIMEOUT = 6.0

_ARGS = (
    "--output-format",
    "stream-json",
    "--verbose",
    "--input-format",
    "stream-json",
    "--settings",
    json.dumps({"disableAllHooks": True}),
    "--strict-mcp-config",
    "--no-session-persistence",
    "--setting-sources",
)
_ASK = json.dumps(
    {"type": "control_request", "request_id": "ask", "request": {"subtype": "initialize"}}
).encode()


async def ask(
    binary: str, folder: str, sources: Sequence[str], plugin: str | None = None
) -> dict[str, Any]:
    """The answer of the CLI at `binary` started in `folder`, whose project settings it reads.

    `sources` are the settings it is given and `plugin` the person's skills and commands
    (`personal.py`), as a session would be. Raises `OSError` when it cannot be started,
    `TimeoutError` when it is too slow and `ValueError` when it gives no answer.
    """
    done = await run_helper(
        binary,
        *_ARGS,
        ",".join(sources),
        *(("--plugin-dir", plugin) if plugin else ()),
        timeout=ASK_TIMEOUT,
        env=sanitized_child_env(),
        cwd=folder,
        given=_ASK + b"\n",
    )
    for line in done.out.splitlines():
        if b'"control_response"' not in line:
            continue
        frame = as_object(line)
        if frame is not None and frame.get("type") == "control_response":
            answer = frame.get("response")
            told = answer.get("response") if isinstance(answer, dict) else None
            if isinstance(told, dict):
                return told
    raise ValueError("no answer to initialize")


def rows(told: dict[str, Any], what: str) -> list[dict[str, Any]]:
    """The list `what` of an answer; `ValueError` when there is none."""
    listed = told.get(what)
    if not isinstance(listed, list):
        raise ValueError(f"no list of {what}")
    return [row for row in listed if isinstance(row, dict)]
