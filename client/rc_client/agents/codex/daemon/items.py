"""The items of a thread's history, as the daemon pages through them."""

from __future__ import annotations

from typing import Any

from .threads import opened_at


def items_of(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """The entries of one `thread/items/list` page, each with its item under `item`.

    Codex answers with entries that say which turn an item is of, and with the bare items before
    it did; both come out as the first.
    """
    data = answer.get("data")
    entries = [entry for entry in data if isinstance(entry, dict)] if isinstance(data, list) else []
    return [entry if isinstance(entry.get("item"), dict) else {"item": entry} for entry in entries]


def stamped_at(entry: dict[str, Any]) -> int | None:
    """The time an entry gives for its item, its end rather than its beginning, in milliseconds."""
    for holder in (entry, entry["item"]):
        for key in ("completedAtMs", "startedAtMs"):
            stamp = holder.get(key)
            if isinstance(stamp, int) and stamp > 0:
                return stamp
    return None


def written_at(entry: dict[str, Any]) -> int | None:
    """When an entry's item was written, in milliseconds; None when nothing in it says."""
    # A turn's id begins with the time the turn did.
    return stamped_at(entry) or opened_at(str(entry.get("turnId") or ""))
