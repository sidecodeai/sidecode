"""The resume after a usage limit that falls due while Claude Code waits at its menu (A35, A63).

The card of that menu makes the session wait on the person, as an approval does. The resume is the
person's own standing answer to it: one Escape closes the menu, and the prompt goes.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from rc_client.sessions import limit_dialog
from rc_client.sessions.hub import SessionEntry
from rc_client.sessions.resume import ALREADY_RUNNING, DEFER_MS, MAX_DEFERRALS, RESUME_PROMPT

from .helpers import tick
from .limit_helpers import NO_AUTO, STOP_WAIT, UPGRADE, Clock, LimitTerminal
from .test_shared_control import (
    AFTER_RESET,
    LIMIT_NOW,
    Harness,
    answer_card,
    card_up,
    cards,
    injected,
    limited,
    menu_over,
    options,
    shown,
    stop_at_limit,
)
from .test_shared_control import harness as harness
from .test_shared_control import menu_timing as menu_timing

# Long enough that a slow machine still finds the person's last key within it.
STILL = 0.4
CALLED_OFF = (
    "<local-command-stdout>Automatic continue cancelled. Your session will wait for your next "
    "message.</local-command-stdout>"
)


class Waiting:
    """A session at the menu that came by itself, and a resume that is still to come."""

    def __init__(self, harness: Harness, entry: SessionEntry, terminal: LimitTerminal) -> None:
        self.harness, self.entry, self.terminal = harness, entry, terminal
        self.clock = Clock(LIMIT_NOW)
        self.card: dict[str, Any] = {}

    async def due(self, later: int = 0) -> None:
        self.clock.now = AFTER_RESET + later
        await self.harness.hub.resumes.tick()

    def resumes(self) -> list[str]:
        return [event["status"] for event in self.harness.events("resume")]

    def untouched(self) -> bool:
        """No key went into the terminal, and no prompt in, or into Up next."""
        sent = [*self.terminal.typed, *injected(self.harness), *self.entry.queue]
        return sent == []


@pytest.fixture
async def waiting(harness: Harness, menu_timing: None, monkeypatch: pytest.MonkeyPatch) -> Waiting:
    terminal = LimitTerminal((STOP_WAIT, NO_AUTO, UPGRADE))
    entry = await limited(harness, terminal)
    at = Waiting(harness, entry, terminal)
    harness.hub.shared.clock = at.clock
    monkeypatch.setattr(harness.hub.resumes, "_clock", at.clock)
    await harness.hub.resumes.set_enabled(True)
    await stop_at_limit(harness, entry)
    at.card = await card_up(harness)
    assert (at.resumes(), shown(entry)) == (["scheduled"], "needs_input")
    return at


async def test_the_menu_is_closed_and_the_prompt_goes_once(waiting: Waiting) -> None:
    await waiting.due()
    await waiting.due(later=10 * DEFER_MS)

    assert waiting.terminal.typed == [limit_dialog.ESCAPE]
    assert injected(waiting.harness) == [RESUME_PROMPT]
    assert waiting.resumes() == ["scheduled", "fired"]
    assert menu_over(waiting.entry)
    resolved = cards(waiting.harness)[-1]
    assert (resolved["status"], resolved["by"]) == ("resolved", "remote")
    assert resolved["answers"] == {"q0": ["close"]}


async def test_it_stays_as_it_is_before_the_time_has_come(waiting: Waiting) -> None:
    await waiting.due(later=-1)

    assert waiting.untouched() and waiting.resumes() == ["scheduled"]


@pytest.mark.parametrize("beside", ["approval", "question", "turn"])
async def test_anything_else_the_session_waits_on_or_does_gives_neither(
    waiting: Waiting, monkeypatch: pytest.MonkeyPatch, beside: str
) -> None:
    state = waiting.entry.shared
    assert state is not None
    if beside == "approval":
        monkeypatch.setitem(state.approvals, "req-9", object())
    elif beside == "question":
        monkeypatch.setattr(state, "question", object())
    else:
        await waiting.entry.channel.begin_turn("terminal")

    await waiting.due()

    assert waiting.untouched() and waiting.terminal.open
    last = waiting.harness.events("resume")[-1]
    assert (last["status"], last["reason"]) == ("cancelled", ALREADY_RUNNING)


async def test_a_menu_the_device_only_told_of_gives_neither(waiting: Waiting) -> None:
    """One it could not read or close: no key is ever pressed there."""
    state = waiting.entry.shared
    assert state is not None and state.limit is not None
    state.limit.mode = limit_dialog.Mode.NOTICED

    await waiting.due()

    assert waiting.untouched() and waiting.resumes() == ["scheduled", "cancelled"]


async def test_a_person_at_the_keyboard_puts_it_off(
    waiting: Waiting, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limit_dialog, "QUIET", STILL)
    waiting.terminal.person_types()
    await waiting.due()

    assert waiting.untouched() and waiting.terminal.open
    assert waiting.resumes() == ["scheduled", "fired", "rescheduled"]
    assert waiting.entry.session.resume is not None
    assert cards(waiting.harness)[-1]["status"] == "pending"

    await asyncio.sleep(1.5 * STILL)
    await waiting.due(later=DEFER_MS)

    assert waiting.terminal.typed == [limit_dialog.ESCAPE]
    assert injected(waiting.harness) == [RESUME_PROMPT]


async def test_a_person_who_stays_at_the_keyboard_keeps_the_menu(
    waiting: Waiting, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limit_dialog, "QUIET", STILL)
    for tries in range(MAX_DEFERRALS + 2):
        waiting.terminal.person_types()
        await waiting.due(later=tries * DEFER_MS)

    assert waiting.untouched() and waiting.terminal.open
    assert waiting.resumes()[-1] == "dropped"
    assert waiting.harness.events("resume")[-1]["reason"] == limit_dialog.BUSY


async def test_a_choice_just_made_in_the_terminal_is_read_before_anything_goes(
    waiting: Waiting,
) -> None:
    """The menu is gone, and what the CLI says of the choice has not been read yet."""
    waiting.terminal.person_answers(2)
    await waiting.due()

    assert waiting.untouched()
    assert cards(waiting.harness)[-1]["by"] == "terminal"
    assert waiting.resumes()[-1] == "rescheduled"

    await waiting.harness.hub.shared.command_output(waiting.entry, CALLED_OFF)
    await waiting.due(later=DEFER_MS)

    assert waiting.untouched() and waiting.resumes()[-1] == "cancelled"


async def test_the_continue_called_off_on_the_card_means_no_resume(waiting: Waiting) -> None:
    assert [option["id"] for option in options(waiting.card)] == ["stop_wait", "no_auto", "close"]
    await answer_card(waiting.harness, waiting.card, ["no_auto"])
    await waiting.harness.hub.shared.command_output(waiting.entry, CALLED_OFF)
    await tick(waiting.harness.hub, waiting.entry, running=False)

    await waiting.due()

    assert waiting.terminal.typed == ["2"]
    assert injected(waiting.harness) == [] and waiting.entry.queue == []
    assert waiting.resumes() == ["scheduled", "cancelled"]
    assert waiting.entry.session.resume is None
