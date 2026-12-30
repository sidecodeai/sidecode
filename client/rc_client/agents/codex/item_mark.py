"""The last item of a thread that an opening of it has read (A81).

The first resume of a thread replays its last items from the daemon, which knows nothing of what
the device has. For a session opened from the past list these are the very rows it was opened with,
so the opening leaves a mark, and the replay goes back no further than that.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ...registry import Registry


def _key(thread_id: str) -> str:
    return f"codex-item:{thread_id}"


def read(registry: Registry, thread_id: str) -> str | None:
    return registry.get_kv(_key(thread_id))


def write(registry: Registry, thread_id: str, item_id: str) -> None:
    registry.set_kv(_key(thread_id), item_id)


def last_finished(items: Iterable[dict[str, Any]]) -> str | None:
    """The id of the newest of `items`, oldest first, that nothing will be added to."""
    found: str | None = None
    for item in items:
        if item.get("id") and item.get("status") != "inProgress":
            found = str(item["id"])
    return found
