"""What a thread did while no client followed it (A86).

A client that resumes a thread hears of what is under way there, and of nothing that ended before.
So the thread's turns and items are asked for, the latest first, back to what the last client had
told, and made into the notifications it would have had, in their order. They go the way of every
other notification, which is the one way in which anything of a thread reaches the apps.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ....errors import RcError
from ....logging_setup import logger
from ..errors import INVALID_REQUEST, METHOD_NOT_FOUND, CodexError
from .items import items_of, stamped_at
from .rpc import DaemonClient
from .threads import opened_at, root_turn

log = logger("rc_client.codex.daemon.missed")

Notice = tuple[str, dict[str, Any]]

# A client is away for seconds, at most for the minutes a record of it is believed.
TURNS = 20
ITEMS_PAGE = 100
MOST_ITEMS = 200
ANSWER_TIMEOUT = 20.0
# How long an answer that was late, or refused for a reason that may pass, is left alone before it
# is asked for again.
ASK_AGAIN = (1.0, 3.0)
# What the last client may not have heard any more was said this long before it stopped, at most.
LAG_MS = 5_000


@dataclass(frozen=True, slots=True)
class Told:
    """How much of a thread the apps have."""

    # Codex's id of the turn under way: empty when nobody has heard it, None when there is no turn.
    turn: str | None
    turns_over: frozenset[str]
    items_over: frozenset[str]
    items_under_way: frozenset[str]
    # When the last client stopped listening, in milliseconds.
    until: int | None

    def is_new(self, moment: int | None) -> bool:
        """Whether the last client may have missed what happened then."""
        return self.until is not None and moment is not None and moment >= self.until - LAG_MS


def status_of(answer: dict[str, Any]) -> str:
    """What a `thread/resume` says the thread is doing: `active`, or how it rests; empty if not."""
    thread = answer.get("thread")
    status = thread.get("status") if isinstance(thread, dict) else None
    return str(status.get("type") or "") if isinstance(status, dict) else ""


def is_listed(answer: dict[str, Any]) -> bool:
    """Whether Codex lists what is in the thread it answers about.

    It does not for a thread in its older history mode: one begun before it had the newer one.
    """
    thread = answer.get("thread")
    return isinstance(thread, dict) and thread.get("historyMode") == "paginated"


async def at_rest(client: DaemonClient, thread_ids: Iterable[str]) -> list[str]:
    """Those of these threads, which a turn waits for, in which nothing is under way."""
    resting: list[str] = []
    for thread_id in thread_ids:
        answer = await _ask(client, "thread/read", {"threadId": thread_id})
        if status_of(answer) not in {"", "active"}:
            resting.append(thread_id)
    return resting


async def read(client: DaemonClient, thread_id: str, told: Told, status: str) -> list[Notice]:
    """The notifications of everything since, the oldest first.

    `status` is the thread's own, which stands in for the turns where Codex does not list them.
    The turns are read before the items: what belongs to a turn that is over is all written then.
    Raises `RcError` when the connection is lost.
    """
    turns = await _turns_since(client, thread_id, told)
    items = await _items_since(client, thread_id, told)
    if turns is None:
        return _by_status(told, status, [notice for _, notice in items])
    return _by_turn(told, status, turns, items)


async def _ask(client: DaemonClient, method: str, params: dict[str, Any]) -> dict[str, Any]:
    """One answer, empty where Codex has none to give, or gives none however often it is asked."""
    for pause in (*ASK_AGAIN, None):
        try:
            return await client.request(method, params, timeout=ANSWER_TIMEOUT)
        except RcError as exc:
            if not client.connected:
                raise
            log.warning("codex did not say what was missed", method=method, error=exc.message[:200])
            if pause is None or _is_final(exc):
                break
        await asyncio.sleep(pause)
    return {}


def _is_final(refusal: RcError) -> bool:
    """Whether Codex would say the same again: it has no such request, or not for this thread."""
    code = refusal.rpc_code if isinstance(refusal, CodexError) else None
    return code in (METHOD_NOT_FOUND, INVALID_REQUEST)


# ------------------------------------------------------------------ the turns


async def _turns_since(
    client: DaemonClient, thread_id: str, told: Told
) -> list[dict[str, Any]] | None:
    """The turn that was under way and every later one, the oldest first; None without a listing."""
    answer = await _ask(
        client,
        "thread/turns/list",
        {
            "threadId": thread_id,
            "limit": TURNS,
            "sortDirection": "desc",
            "itemsView": "notLoaded",
        },
    )
    listed = answer.get("data")
    if not isinstance(listed, list):
        return None
    turns = [turn for turn in listed if isinstance(turn, dict) and turn.get("id")]
    return list(reversed(_latest(turns, told)))


def _latest(turns: list[dict[str, Any]], told: Told) -> list[dict[str, Any]]:
    """Of the turns, the latest first, those the apps do not have or have as one under way."""
    ids = [str(turn["id"]) for turn in turns]
    if told.turn in ids:
        return turns[: ids.index(told.turn) + 1]
    latest: list[dict[str, Any]] = []
    for turn, turn_id in zip(turns, ids, strict=True):
        if turn_id in told.turns_over:
            break
        new = told.is_new(opened_at(turn_id) or _began_at(turn))
        if new or (told.turn == "" and not latest):
            latest.append(turn)
        if not new:
            # Where nobody had heard the id of the turn that was under way, this is that turn.
            break
    return latest


def _began_at(turn: dict[str, Any]) -> int | None:
    seconds = turn.get("startedAt")
    return int(seconds * 1000) if isinstance(seconds, int | float) else None


# ------------------------------------------------------------------ the items


async def _items_since(
    client: DaemonClient, thread_id: str, told: Told
) -> list[tuple[str, Notice]]:
    """The items that have ended since, each beside the id of its turn, the oldest first.

    Codex lists an item once it has ended, in the order of the ends, and says by itself what is
    under way.
    """
    sought = set(told.items_under_way)
    found: list[dict[str, Any]] = []
    params = {"threadId": thread_id, "limit": ITEMS_PAGE, "sortDirection": "desc"}
    looked, met = 0, False
    while looked < MOST_ITEMS and not (met and not sought):
        page = await _ask(client, "thread/items/list", params)
        entries = items_of(page)
        for entry in entries:
            # Of what is older than an item the apps have, only what was under way is news.
            met = met or _id_of(entry) in told.items_over
            if not met or _id_of(entry) in sought:
                found.append(entry)
            sought.discard(_id_of(entry))
        looked += len(entries)
        cursor = page.get("nextCursor")
        if not entries or not isinstance(cursor, str):
            break
        params = {**params, "cursor": cursor}
    if not met:
        # No item in reach is one they have, so the times tell. What has none may be very old.
        found = [each for each in found if told.is_new(stamped_at(each)) or _known(each, told)]
    return [_as_notice(entry, told) for entry in reversed(found)]


def _known(entry: dict[str, Any], told: Told) -> bool:
    return _id_of(entry) in told.items_under_way


def _id_of(entry: dict[str, Any]) -> str:
    return str(entry["item"].get("id") or "")


def _as_notice(entry: dict[str, Any], told: Told) -> tuple[str, Notice]:
    """An item's end beside the id of its turn, which says nothing of one that began long before."""
    turn_id = "" if _known(entry, told) else str(entry.get("turnId") or "")
    item = {"startedAtMs": entry.get("startedAtMs"), **entry["item"]}
    return turn_id, ("item/completed", {"item": item, "completedAtMs": entry.get("completedAtMs")})


# ------------------------------------------------------------------ the order


def _by_status(told: Told, status: str, items: list[Notice]) -> list[Notice]:
    """The items, and of the turns what the thread's status tells."""
    if status == "active":
        return [("thread/status/changed", {"status": {"type": "active"}}), *items]
    return [*items, *_end(told)] if status else items


def _by_turn(
    told: Told, status: str, turns: list[dict[str, Any]], items: list[tuple[str, Notice]]
) -> list[Notice]:
    """Every turn from its beginning to its end, with its items between them.

    A review's own turn is listed before the one it was asked for in, and has the items of both:
    they are told in the order of their ends.
    """
    waiting = list(items)

    def take(*turn_ids: str | None) -> list[Notice]:
        taken = [notice for of_turn, notice in waiting if of_turn in turn_ids]
        waiting[:] = [each for each in waiting if each[0] not in turn_ids]
        return taken

    ids = {str(turn["id"]) for turn in turns}
    notices = take("", *({told.turn, *told.turns_over} - ids))
    if told.turn and told.turn not in ids and (turns or status != "active"):
        notices += _end(told)
    for turn in turns:
        turn_id = str(turn["id"])
        if turn_id != told.turn:
            notices.append(("turn/started", {"turn": turn}))
        notices += take(turn_id, root_turn(turn))
        if turn.get("status") != "inProgress" and not _ends_with_another(turn):
            notices.append(("turn/completed", {"turn": turn}))
    # An item that is left is of a turn begun since the turns were listed: Codex tells of it itself.
    return notices


def _ends_with_another(turn: dict[str, Any]) -> bool:
    """Whether it is a review's own turn, which is listed as interrupted once it is over.

    Nothing says when it ended: its end is that of the turn it was asked for in.
    """
    return root_turn(turn) != turn["id"] and turn.get("completedAt") is None


def _end(told: Told) -> list[Notice]:
    """The end of the turn that was under way, when nothing says how it ended."""
    if told.turn is None:
        return []
    return [("turn/completed", {"turn": {"id": told.turn, "status": "completed"}})]
