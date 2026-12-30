"""A slash command that only reports, as the apps are shown it: an echo and one finished block.

A terminal draws such a report as a panel of its own; an app draws it as a `tool_call` (A27). It is
said when it is there and not announced before: a call under way makes the session's line in an app
say that the agent is at work, which it is not.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ..errors import RcError
from ..models import now_ms
from ..sessions.channel import SessionChannel

# The text of a report, and the line that sums it up where there is one.
Produce = Callable[[], Awaitable[tuple[str, str | None]]]


async def echo(channel: SessionChannel, text: str, block_id: str) -> None:
    """The `user_message` for the command, under the app's own request id (A12)."""
    fields: dict[str, Any] = {"block_id": block_id, "text": text, "source": "remote"}
    if channel.session.control == "shared":
        fields["delivery"] = "delivered"
    await channel.emit("user_message", **fields)


async def report(channel: SessionChannel, name: str, block_id: str, produce: Produce) -> None:
    """Run an information command as the one block a terminal would have printed."""
    await echo(channel, f"/{name}", block_id)
    started = now_ms()
    block: dict[str, Any] = {
        "block_id": f"command:{block_id}",
        "tool": f"/{name}",
        "tool_kind": "other",
        "title": f"/{name}",
        "started_at": started,
    }
    try:
        text, summary = await produce()
    except RcError as exc:
        # The reply says it to who asked; the block says it to whoever reads the conversation.
        await channel.emit("tool_call", status="failed", output=exc.message, **_ended(block))
        raise
    fields = _ended(block)
    if summary:
        fields["summary"] = summary
    await channel.emit("tool_call", status="succeeded", output=text, **fields)


def _ended(block: dict[str, Any]) -> dict[str, Any]:
    ended = now_ms()
    return {**block, "ended_at": ended, "duration_ms": max(0, ended - int(block["started_at"]))}
