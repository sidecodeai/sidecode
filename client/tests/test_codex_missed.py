"""What of a thread's history is news to the client that comes back to it (A86)."""

from __future__ import annotations

from typing import Any, cast

import pytest

from rc_client.agents.codex.daemon import missed
from rc_client.agents.codex.daemon.missed import ITEMS_PAGE, LAG_MS, MOST_ITEMS, TURNS, Told
from rc_client.agents.codex.daemon.rpc import DaemonClient
from rc_client.agents.codex.errors import INVALID_REQUEST, METHOD_NOT_FOUND, CodexError
from rc_client.errors import RcError
from tests.test_codex_daemon_sessions import THREAD

# When the last client stopped listening.
STOPPED = 1_798_000_000_000
# What an app-server answers that lists no turns.
NO_SUCH_METHOD = CodexError("unknown method", METHOD_NOT_FOUND)


@pytest.fixture(autouse=True)
def no_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(missed, "ASK_AGAIN", (0.0, 0.0))


class History:
    """A thread's turns and items, as Codex lists them: from the latest back, a page at a time."""

    def __init__(self, turns: list[dict[str, Any]], entries: list[dict[str, Any]]) -> None:
        self._listed = {"thread/turns/list": turns, "thread/items/list": entries}
        self.asked: list[str] = []
        # How it fails the next times it is asked for a listing, before it answers.
        self.failures: dict[str, list[RcError]] = {}
        self.connected = True

    async def request(self, method: str, params: dict[str, Any], timeout: float) -> dict[str, Any]:
        self.asked.append(method)
        if not self.connected:
            raise RcError("agent_unavailable", "not connected")
        if self.failures.get(method):
            raise self.failures[method].pop(0)
        begin = int(params.get("cursor") or 0)
        end = begin + int(params["limit"])
        rows = list(reversed(self._listed[method]))
        more = {"nextCursor": str(end)} if end < len(rows) else {}
        return {"data": rows[begin:end], **more}


def turn(number: int, status: str = "completed", began: int = STOPPED) -> dict[str, Any]:
    return {"id": f"turn-{number}", "status": status, "startedAt": began // 1000}


def said(number: int, at: int | None = STOPPED, of: str = "turn-1") -> dict[str, Any]:
    """One whole message of a turn."""
    item = {"type": "agentMessage", "id": f"text-{number}", "text": f"Word {number}."}
    return {"turnId": of, "item": item, "startedAtMs": at, "completedAtMs": at}


def told(turn: str | None = "turn-1", over: set[str] | None = None, *under_way: str) -> Told:
    return Told(
        turn=turn,
        turns_over=frozenset({"turn-0"}),
        items_over=frozenset(over or set()),
        items_under_way=frozenset(under_way),
        until=STOPPED,
    )


async def news(history: History, told: Told, status: str = "active") -> list[str]:
    """What the client takes in, each notice by its name and what it is about."""
    found = []
    for method, params in await missed.read(cast(DaemonClient, history), THREAD, told, status):
        about = params.get("turn") or params.get("item") or {}
        found.append(f"{method} {about.get('id', '')}".strip())
    return found


async def test_it_looks_back_to_the_last_item_the_apps_have() -> None:
    history = History([turn(1, "inProgress")], [said(number) for number in range(1, 6)])
    found = await news(history, told("turn-1", {"text-3"}))
    assert found == ["item/completed text-4", "item/completed text-5"]


async def test_an_item_under_way_is_looked_for_behind_the_others() -> None:
    """A command of long ago can end while nobody listens."""
    entries = [said(number, STOPPED - LAG_MS - 1) for number in range(1, ITEMS_PAGE + 20)]
    history = History([turn(1, "inProgress")], entries)
    last = f"text-{ITEMS_PAGE + 19}"
    assert await news(history, told("turn-1", {last}, "text-5")) == ["item/completed text-5"]
    assert history.asked.count("thread/items/list") == 2


async def test_it_does_not_read_the_whole_history_of_a_long_thread() -> None:
    entries = [said(number, STOPPED - LAG_MS - 1) for number in range(5 * MOST_ITEMS)]
    history = History([turn(1, "inProgress")], entries)
    assert await news(history, told("turn-1", None, "call-1")) == []
    assert history.asked.count("thread/items/list") == MOST_ITEMS // ITEMS_PAGE


async def test_the_times_tell_where_the_apps_have_none_of_the_items() -> None:
    long_ago = STOPPED - LAG_MS - 1
    entries = [said(1, None), said(2, long_ago), said(3, STOPPED - LAG_MS), said(4, STOPPED + 1)]
    history = History([turn(1, "inProgress")], entries)
    assert await news(history, told()) == ["item/completed text-3", "item/completed text-4"]


async def test_what_is_listed_has_ended_whether_codex_knows_when_or_not() -> None:
    entry = said(1) | {"completedAtMs": None}
    history = cast(DaemonClient, History([turn(1, "inProgress")], [entry]))
    ((method, params),) = await missed.read(history, THREAD, told(), "active")
    assert (method, params["completedAtMs"]) == ("item/completed", None)
    assert params["item"] == entry["item"] | {"startedAtMs": STOPPED}


async def test_what_outlived_its_turn_is_told_first() -> None:
    """A command can end after the turn it began in, which the apps were told is over."""
    history = History([turn(0), turn(1)], [said(1), said(2, of="turn-0")])
    found = await news(history, told())
    assert found == ["item/completed text-2", "item/completed text-1", "turn/completed turn-1"]


@pytest.mark.parametrize(
    ("status", "found"),
    [
        ("inProgress", ["turn/started turn-2"]),
        ("completed", ["turn/started turn-2", "turn/completed turn-2"]),
    ],
)
async def test_the_latest_turn_is_the_one_whose_id_nobody_had_heard(
    status: str, found: list[str]
) -> None:
    long_ago = STOPPED - LAG_MS - 1000
    history = History([turn(1, began=long_ago), turn(2, status, long_ago)], [])
    assert await news(history, told("")) == found


async def test_one_that_began_just_before_the_stop_is_that_turn_alone() -> None:
    """The turn before it is over, and the apps have heard so."""
    earlier = turn(1, "failed", STOPPED - 3_600_000)
    history = History([earlier, turn(2, "inProgress", STOPPED - 1000)], [])
    assert await news(history, told("")) == ["turn/started turn-2"]


async def test_a_turn_out_of_reach_is_over() -> None:
    """So many have run since that the one the apps are shown is not among the latest."""
    turns = [turn(number, began=STOPPED + 1000) for number in range(1, TURNS + 3)]
    found = await news(History(turns, []), told(), "idle")
    assert found[:3] == ["turn/completed turn-1", "turn/started turn-3", "turn/completed turn-3"]
    assert found[-1] == f"turn/completed turn-{TURNS + 2}"


@pytest.mark.parametrize(
    ("status", "found"),
    [
        ("active", ["thread/status/changed", "item/completed text-1"]),
        ("idle", ["item/completed text-1", "turn/completed turn-1"]),
        ("", ["item/completed text-1"]),
    ],
)
async def test_the_status_tells_where_no_turns_are_listed(status: str, found: list[str]) -> None:
    history = History([], [said(1)])
    history.failures["thread/turns/list"] = [NO_SUCH_METHOD]
    assert await news(history, told(), status) == found


async def test_a_thread_at_work_that_lists_no_turn_has_ended_none() -> None:
    assert await news(History([], []), told(), "active") == []


@pytest.mark.parametrize("method", ["thread/turns/list", "thread/items/list"])
@pytest.mark.parametrize(
    "failure",
    [RcError("timeout", "codex timed out"), CodexError("failed to read the rollout", -32603)],
    ids=["late", "refused"],
)
async def test_what_may_only_be_busy_is_asked_again(method: str, failure: RcError) -> None:
    history = History([turn(1)], [said(1)])
    history.failures[method] = [failure, failure]
    assert await news(history, told()) == ["item/completed text-1", "turn/completed turn-1"]
    assert history.asked.count(method) == 3


async def test_it_goes_on_without_an_answer_it_never_gets() -> None:
    history = History([turn(1)], [said(1)])
    history.failures["thread/items/list"] = [RcError("timeout", "codex timed out")] * 9
    assert await news(history, told()) == ["turn/completed turn-1"]
    assert history.asked.count("thread/items/list") == 3


@pytest.mark.parametrize("code", [METHOD_NOT_FOUND, INVALID_REQUEST])
async def test_what_codex_refuses_for_good_is_asked_for_once(code: int) -> None:
    """A thread that is gone from the disk, for one."""
    history = History([turn(1)], [said(1)])
    history.failures["thread/items/list"] = [CodexError("not for this thread", code)]
    assert await news(history, told()) == ["turn/completed turn-1"]
    assert history.asked.count("thread/items/list") == 1


async def test_a_lost_connection_is_no_answer() -> None:
    history = History([turn(1)], [said(1)])
    history.connected = False
    with pytest.raises(RcError):
        await news(history, told())
