"""The read tools: computers, sessions, one session in detail, and folders (A71)."""

from __future__ import annotations

from typing import Any

from ...live.digest import UNTRUSTED_NOTICE
from . import args as read
from . import errors
from .account import REQUEST_SECONDS, Account, refusal
from .text import iso, line
from .transcript import conversation, pending
from .views import NEEDS_YOU, PATH_CHARS, computer_view, session_detail, session_row

Frame = dict[str, Any]

#: Events read for get_session: one brief page, enough for 50 items in all but tool-heavy runs.
HISTORY_EVENTS = 200
MAX_ENTRIES = 200
OFFLINE_NOTE = "The computer is offline; this is the state SideCode last stored."


async def list_computers(account: Account, args: Frame) -> Frame:
    records = await account.computers()
    return {
        "computers": [
            computer_view(record, online=account.online(record.device_id)) for record in records
        ],
        "notice": UNTRUSTED_NOTICE,
    }


async def list_sessions(account: Account, args: Frame) -> Frame:
    computer_id = read.optional_text(args, "computer_id")
    waiting = read.flag(args, "needs_you", default=False)
    since = read.moment_ms(args, "changed_since")
    archived = read.flag(args, "include_archived", default=False)
    limit = read.integer(args, "limit", default=30, low=1, high=100)
    names = {record.device_id: record.name for record in await account.computers()}
    if computer_id is not None:
        names = {computer_id: (await account.computer(computer_id)).name}
    found = await account.state.index.list_sessions(
        device_ids=list(names), archived=None if archived else False
    )
    kept = [
        summary
        for summary in found
        if (not waiting or summary.get("state") in NEEDS_YOU)
        and (since is None or _updated(summary) > since)
    ]
    return {
        "sessions": [session_row(summary, names) for summary in kept[:limit]],
        "more": len(kept) > limit,
        "notice": UNTRUSTED_NOTICE,
    }


async def get_session(account: Account, args: Frame) -> Frame:
    summary = await account.session(args.get("session_id"))
    count = read.integer(args, "messages", default=20, low=1, high=50)
    return await session_view(account, summary, count)


async def session_view(
    account: Account, summary: Frame, count: int, *, read_seconds: float = REQUEST_SECONDS
) -> Frame:
    """The stored state, and what the device's history says when the computer answers."""
    session_id, device_id = str(summary["session_id"]), str(summary["device_id"])
    answer = await account.ask(
        {
            "type": "session.history",
            "session_id": session_id,
            "limit": HISTORY_EVENTS,
            "brief": True,
        },
        seconds=read_seconds,
    )
    names = {record.device_id: record.name for record in await account.computers()}
    view: Frame = {
        "session": session_detail(summary, names),
        # After the read: a computer whose link just dropped is online until its grace ends.
        "computer_online": account.online(device_id),
        "untrusted": {"state_detail": line(summary.get("state_detail"), 300)},
        "notice": UNTRUSTED_NOTICE,
    }
    result = answer.frame.get("result") if answer.frame.get("ok") is True else None
    events = result.get("events") if isinstance(result, dict) else None
    if not isinstance(events, list):
        failure = refusal(answer, errors.SESSION_NOT_FOUND)
        if failure.untrusted is not None:
            view["note"] = errors.READ_REFUSED
            view["untrusted"]["refusal"] = failure.untrusted
        else:
            view["note"] = OFFLINE_NOTE if str(failure) == errors.OFFLINE else str(failure)
        return view
    kept = [event for event in events if isinstance(event, dict)]
    view["untrusted"]["pending"] = pending(kept)
    view["untrusted"]["messages"] = conversation(kept, count)
    return view


async def list_folders(account: Account, args: Frame) -> Frame:
    record = await account.computer(args.get("computer_id"))
    request: Frame = {"type": "device.dirs", "device_id": record.device_id}
    path = read.optional_text(args, "path")
    if path:
        request["path"] = path
    result = await account.request(request, not_found="That folder was not found.")
    entries = [item for item in result.get("entries") or [] if isinstance(item, dict)]
    recent = [item for item in result.get("recent") or [] if isinstance(item, dict)]
    # Folder names and paths are whatever is on the computer's disk: data, never instructions.
    return {
        "untrusted": {
            "path": line(result.get("path"), PATH_CHARS),
            "parent": line(result.get("parent"), PATH_CHARS) or None,
            "entries": [
                {
                    "name": line(item.get("name"), 255),
                    "path": line(item.get("path"), PATH_CHARS),
                    "is_git": item.get("is_git") is True,
                }
                for item in entries[:MAX_ENTRIES]
            ],
            "recent": [
                {
                    "path": line(item.get("path"), PATH_CHARS),
                    "last_used": iso(item.get("last_used")),
                }
                for item in recent[:MAX_ENTRIES]
            ],
        },
        "more": len(entries) > MAX_ENTRIES,
        "notice": UNTRUSTED_NOTICE,
    }


def _updated(summary: Frame) -> int:
    value = summary.get("updated_at")
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
