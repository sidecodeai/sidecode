"""The person uses the keyboard while the device changes a setting in the same terminal.

Their key may move the highlight, answer the question or close the dialog. The device then presses
neither `s` nor Enter, and Escape, which would stop a turn, only for a dialog that is still there.
What each key leads to was seen on Claude Code 2.1.358.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from rc_client.sessions import typist
from tests.test_typist import Harness
from tests.test_typist_in_turn import RULE, BoxTerminal, harness, refusal, screen, working

__all__ = ["harness"]

PICKER = "Select model\n\u276f 1. Default (recommended)\n  2. Opus\n  s to use this session only\n"
QUESTION = f"Switch model?\n {typist.HIGHLIGHT} 1. Yes, switch to Opus\n   2. No, go back\n"
PERMISSION = f"{RULE}\n Bash command\n Do you want to proceed?\n \u276f 1. Yes\n   2. No\n"


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(typist, "CLOSE_WAIT", 0.02)


class Shared(BoxTerminal):
    """The person presses `key` once `when` holds, right after the device has looked."""

    def __init__(self, key: str, when: Callable[[Shared], bool], **known: Any) -> None:
        super().__init__(**known)
        self.key = key
        self.when = when
        # The proxy keeps what was drawn since the last key, and a step draws the rows alone.
        self.stepped = False

    async def keys(self, data: str, clear: bool = False) -> Any:
        self.stepped = clear and self.showing == "model"
        return await super().keys(data, clear)

    def _press(self, data: str) -> None:
        self.stepped = self.stepped and data != typist.ESCAPE
        super()._press(data)

    def _drawn(self) -> str:
        whole = super()._drawn()
        rows = (line for line in whole.splitlines() if "Select" not in line and " · " not in line)
        return "\n".join(rows) if self.stepped and self.showing == "model" else whole

    async def screen(self) -> Any:
        seen = await super().screen()
        if self.key and self.when(self):
            key, self.key = self.key, ""
            self.idle_for = 0.0
            self._press(key)
            if self.showing == "none":
                self.drawn += screen(self.box, self.conversation)
        return seen


def at_the_picker(terminal: Shared) -> bool:
    return terminal.showing == "model" and terminal.row == 2


def at_the_slider(terminal: Shared) -> bool:
    return terminal.showing == "effort"


def at_the_question(terminal: Shared) -> bool:
    return terminal.showing in {"switch", "change"}


def nothing_was_done(terminal: Shared) -> None:
    assert (terminal.applied_model, terminal.applied_effort) == (None, None)
    assert not terminal.escaped_turn
    assert (terminal.showing, terminal.box, terminal.sent) == ("none", "", [])


@pytest.mark.parametrize("in_turn", [True, False])
@pytest.mark.parametrize("key", [typist.DOWN, typist.ESCAPE])
async def test_a_key_of_theirs_in_the_picker_leaves_the_model_as_it_was(
    harness: Harness, key: str, in_turn: bool
) -> None:
    terminal = Shared(key, at_the_picker, in_turn=in_turn)
    entry = await harness.attach(terminal)
    await harness.hub.shared.tick(entry, running=in_turn)

    assert await refusal(harness, model="opus") == ("conflict", typist.BUSY)

    assert typist.THIS_SESSION not in terminal.typed
    nothing_was_done(terminal)


async def test_a_picker_they_closed_gets_no_escape_with_no_turn_either(harness: Harness) -> None:
    """It would stop the turn of a line they sent since, or open the menu for going back."""
    terminal = Shared(typist.ESCAPE, at_the_picker, in_turn=False)
    await harness.attach(terminal)

    assert await refusal(harness, model="opus") == ("conflict", typist.BUSY)

    assert typist.ESCAPE not in terminal.typed


@pytest.mark.parametrize("key", [typist.LEFT, typist.ESCAPE])
async def test_a_key_of_theirs_on_the_slider_leaves_the_effort_as_it_was(
    harness: Harness, key: str
) -> None:
    terminal = Shared(key, at_the_slider)
    await working(harness, terminal)

    assert await refusal(harness, effort="max") == ("conflict", typist.BUSY)

    assert typist.THIS_SESSION not in terminal.typed
    nothing_was_done(terminal)


@pytest.mark.parametrize("in_turn", [True, False])
@pytest.mark.parametrize("key", [typist.DOWN, typist.ESCAPE])
@pytest.mark.parametrize(
    "settings", [{"model": "opus"}, {"effort": "max"}], ids=["model", "effort"]
)
async def test_the_question_they_touched_is_not_answered_and_nothing_stays_open(
    harness: Harness, settings: dict[str, str], key: str, in_turn: bool
) -> None:
    """Escape goes back to the picker, where Enter would save the model as their default."""
    terminal = Shared(key, at_the_question, in_turn=in_turn, asks_to_switch=True)
    entry = await harness.attach(terminal)
    await harness.hub.shared.tick(entry, running=in_turn)

    assert await refusal(harness, **settings) == ("conflict", typist.BUSY)

    assert terminal.typed.count(typist.ENTER) == 1
    nothing_was_done(terminal)


async def test_a_command_they_typed_beside_is_not_entered(harness: Harness) -> None:
    class Typing(BoxTerminal):
        def _press(self, data: str) -> None:
            super()._press(data)
            if data == typist.MODEL_COMMAND:
                self.box += "x"
                self.idle_for = 0.0

    terminal = Typing()
    await working(harness, terminal)

    assert await refusal(harness, model="opus") == ("conflict", typist.UNSENT)

    assert (terminal.box, terminal.sent) == ("/modelx", [])
    assert typist.ENTER not in terminal.typed


async def test_a_key_that_leaves_no_letter_takes_the_command_back(harness: Harness) -> None:
    class Moving(BoxTerminal):
        """The pointer moves over the window, which reaches the proxy like a key."""

        async def screen(self) -> Any:
            self.idle_for = 0.0 if self.box else self.idle_for
            return await super().screen()

    terminal = Moving()
    await working(harness, terminal)

    assert await refusal(harness, model="opus") == ("conflict", typist.BUSY)

    assert (terminal.box, terminal.sent) == ("", [])
    assert typist.ENTER not in terminal.typed


async def test_a_permission_prompt_behind_the_picker_is_not_answered(harness: Harness) -> None:
    """It is drawn once the picker is gone, and one more Escape would refuse what it asks for."""

    class Waiting(BoxTerminal):
        def _press(self, data: str) -> None:
            was = self.showing
            super()._press(data)
            self.unmarked = self.showing == "model"
            if was == "model" and self.showing == "none":
                self.dialog = True
                self.drawn += PERMISSION

    terminal = Waiting()
    await working(harness, terminal)

    assert await refusal(harness, model="opus") == ("conflict", typist.REFUSED)

    assert terminal.typed.count(typist.ESCAPE) == 1


@pytest.mark.parametrize(
    ("text", "last"),
    [
        (PICKER, True),
        (screen("") + PICKER, True),
        (QUESTION + PICKER, True),
        (screen("") + QUESTION, True),
        ("Effort\n  \u2190/\u2192 to adjust \u00b7 s to use this session only\n", True),
        ("Sel ct mod l\n  1. Default\n", True),
        (PICKER + screen(""), False),
        (PICKER + PERMISSION, False),
        (PERMISSION, False),
        ("line 4 of the answer\n", False),
        ("", False),
    ],
)
def test_whether_a_dialog_is_the_last_that_was_drawn(text: str, last: bool) -> None:
    assert typist.dialog_last(text) is last


@pytest.mark.parametrize(
    ("text", "last"),
    [("", True), ("\u276f Fable\n  Opus\n", True), (screen(""), False), (PERMISSION, False)],
)
def test_an_open_dialog_is_there_until_something_takes_its_place(text: str, last: bool) -> None:
    assert typist.dialog_last(text, opened=True) is last
