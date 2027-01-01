"""A client that is replaced while Claude Code is in a terminal the device types into (A86).

The proxy of the terminal dials the next client by itself, apart from the bridge. The menu that
Claude Code shows at the usage limit stays up, and so does its card in the apps.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from rc_client.errors import RcError
from rc_client.sessions import limit_dialog, shared
from rc_client.sessions import mirror as mirror_module
from tests.limit_helpers import (
    CONVERSATION,
    CREDITS,
    PROMPT_BOX,
    SAID,
    STOP_WAIT,
    WAIT_AT,
    menu_text,
    quick,
)
from tests.restart_helpers import (
    Machine,
    Run,
    Terminal,
    at_work,
    cards,
    idle,
    prompt,
    send,
    taken,
    until,
    words,
)


async def test_stop_waits_for_the_terminal_as_well(machine: Machine) -> None:
    """The bridge has dialled, and the proxy that takes the keys has still to."""
    terminal, first = await at_work(machine)
    await first.stop()
    await terminal.hang_up()

    second = await machine.client()
    terminal.dial(proxy=False)
    await second.attached()
    stopping = asyncio.create_task(second.hub.stop({"session_id": "sess-1"}))
    await asyncio.sleep(0.05)
    assert not stopping.done() and terminal.typed == []
    terminal.dial()
    await asyncio.wait_for(stopping, timeout=5)
    assert terminal.typed == [limit_dialog.ESCAPE]


async def test_a_terminal_the_device_never_typed_into_is_not_waited_for(
    machine: Machine,
) -> None:
    """A CLI started without the shim has a bridge and no proxy."""
    terminal = machine.terminal()
    first = await machine.client()
    terminal.dial(proxy=False)
    await first.attached()
    await first.stop()

    second = await machine.client()
    await second.attached()
    with pytest.raises(RcError) as refused:
        await asyncio.wait_for(second.hub.stop({"session_id": "sess-1"}), timeout=0.5)
    assert refused.value.code == "conflict"


# ------------------------------------------------------------ the usage limit


def limited(uuid: str, resets_in: int = 3600) -> dict[str, Any]:
    """The row of a request the account's usage limit refused."""
    resets = int(time.time()) + resets_in
    row = words(SAID, uuid) | {"isApiErrorMessage": True, "error": "rate_limit"}
    quota = {"rateLimitType": "five_hour", "resetsAt": resets, "status": "rejected"}
    return row | {"apiErrorStatus": 429, "quotaLimits": quota}


async def at_the_menu(machine: Machine) -> tuple[Terminal, Run]:
    """Claude Code shows its menu, and the apps its card."""
    terminal, first = await at_work(machine)
    terminal.screen = CONVERSATION + menu_text([STOP_WAIT, WAIT_AT, CREDITS])

    def closes(keys: str) -> None:
        terminal.screen += PROMPT_BOX

    terminal.on_keys = closes
    terminal.write(limited("e1"))
    await until(lambda: first.entry().session.state == "needs_input", "the menu's card")
    return terminal, first


async def test_the_usage_limit_menu_is_answered_through_the_next_client(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The menu stays up in the terminal, and so does its card."""
    quick(monkeypatch)
    terminal, first = await at_the_menu(machine)
    # It is looked at without a pause, also while the terminal goes with the client.
    monkeypatch.setattr(limit_dialog, "WATCH_POLL", 0.0)
    await asyncio.sleep(0.05)
    await first.stop()
    assert terminal.typed == [] and [status for _, status in cards(first, "question")] == [
        "pending"
    ]

    monkeypatch.setattr(limit_dialog, "WATCH_POLL", 0.02)
    second = await machine.client()
    assert second.said["sess-1"]["state"] == "needs_input"
    await second.attached()
    await asyncio.sleep(0.2)
    assert second.events("question") == [], "the card the apps have is the menu's still"
    [card] = first.events("question")
    [asked] = card["questions"]
    option = next(each for each in asked["options"] if "Wait" in each["label"])
    await second.hub.answer(
        {
            "session_id": "sess-1",
            "request_id": card["request_id"],
            "answers": {asked["id"]: [option["id"]]},
        }
    )
    await until(lambda: terminal.typed, "the key")
    assert terminal.typed == ["2"]
    await until(lambda: cards(second, "question"), "the card's end")
    assert cards(second, "question") == [(card["request_id"], "resolved")]


async def test_a_menu_the_person_closes_in_the_terminal_takes_its_card_along(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next client follows it on, as the last one did."""
    quick(monkeypatch)
    terminal, first = await at_the_menu(machine)
    await first.stop()

    second = await machine.client()
    await second.attached()
    terminal.idle_for = 0.0
    terminal.screen += PROMPT_BOX
    await until(lambda: second.events("question"), "the card's end")
    [asked], [closed] = first.events("question"), second.events("question")
    assert (closed["request_id"], closed["status"], closed["by"]) == (
        asked["request_id"],
        "resolved",
        "terminal",
    )
    assert terminal.typed == []


async def test_a_message_that_waits_for_the_limit_s_reset_goes_out_then(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No menu is up. The account is asked nothing before, and nothing else wakes the session."""
    quick(monkeypatch)
    for module in (limit_dialog, shared):
        monkeypatch.setattr(module, "RESET_LEAD_MS", 0)
    monkeypatch.setattr(limit_dialog, "WAKE_MARGIN", 0.05)
    monkeypatch.setattr(mirror_module, "SCAN_INTERVAL", 60.0)
    terminal, first = await idle(machine)
    terminal.screen = CONVERSATION + PROMPT_BOX
    terminal.write(prompt("mend the tests", "u1"), limited("e1", resets_in=2))
    state = first.entry().shared
    assert state is not None
    await until(lambda: state.limit_until_ms is not None, "the stop at the limit")
    await until(lambda: state.limit is None, "the look for a menu")
    assert (await send(first, "m-1", "go on", mode="queue"))["accepted"] == "queued"
    await first.stop()

    second = await machine.client()
    await second.attached()
    await asyncio.sleep(0.2)
    assert taken(terminal) == []
    await until(lambda: taken(terminal) == ["go on"], "the message")
