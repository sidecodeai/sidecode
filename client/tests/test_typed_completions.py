"""A command with named words that is sent without any (A80), as Claude Code 2.1.358 takes it.

The first Enter only completes it: the box then holds the command, a space and a hint of its words,
no row is written and nothing goes to the model. The next Enter runs it.
"""

from __future__ import annotations

from typing import Any

import pytest

from rc_client.sessions import typist
from rc_client.sessions.shared import SharedState
from tests.test_typed_commands import harness, refusal, run
from tests.test_typist import Harness
from tests.test_typist_in_turn import BoxTerminal

__all__ = ["harness"]

ENTER_AND_LOOK = [typist.ENTER, typist.REDRAW]


class Completing(BoxTerminal):
    """Takes `needed` Enters for a command without words, and shows the hint after the first."""

    def __init__(self, hint: str = "[issue] [priority]", needed: int = 2, **known: Any) -> None:
        super().__init__(in_turn=False, **known)
        self.hint = hint
        self.needed = needed
        self.entered = 0

    def _press(self, data: str) -> None:
        whole = self.box
        if data == typist.ENTER and whole.rstrip() == "/tidy":
            self.entered += 1
            if self.entered < self.needed:
                self.box = "/tidy "
                return
            self.box = "/tidy"
        if data == typist.REDRAW and whole == "/tidy ":
            self.box = self.shown()
        super()._press(data)
        if data == typist.REDRAW:
            self.box = whole

    def shown(self) -> str:
        return f"/tidy  {self.hint}"


@pytest.mark.parametrize("hint", ["[issue] [priority]", "<what>", "[issue]\n  [priority]"])
async def test_a_command_enter_only_completed_is_entered_once_more(
    harness: Harness, hint: str
) -> None:
    terminal = Completing(hint)
    entry = await harness.attach(terminal)

    await run(harness, "tidy")

    assert terminal.typed == ["/tidy", typist.REDRAW, *ENTER_AND_LOOK, *ENTER_AND_LOOK]
    assert (terminal.box, terminal.sent) == ("", ["/tidy"])
    assert [event["text"] for event in harness.events("user_message")] == ["/tidy"]
    assert await harness.hub.shared.typed_command(entry, "/tidy") is True


@pytest.mark.parametrize("words", [None, "notes.md"])
async def test_a_command_that_ran_is_entered_once(harness: Harness, words: str | None) -> None:
    terminal = BoxTerminal(in_turn=False)
    await harness.attach(terminal)

    await run(harness, "tidy", words)

    assert terminal.typed.count(typist.ENTER) == 1
    assert len(terminal.sent) == 1


async def test_a_box_that_shows_something_else_after_enter_is_left_alone(harness: Harness) -> None:
    class Suggesting(BoxTerminal):
        def _press(self, data: str) -> None:
            super()._press(data)
            if data == typist.ENTER:
                self.box = 'Try "/tidy  notes.md"'

    terminal = Suggesting(in_turn=False)
    await harness.attach(terminal)

    await run(harness, "tidy")

    assert terminal.typed == ["/tidy", typist.REDRAW, *ENTER_AND_LOOK]


async def refused_and_gone(harness: Harness, terminal: Completing) -> None:
    entry = await harness.attach(terminal)

    assert await refusal(harness, "tidy") == ("conflict", typist.BUSY)

    assert (terminal.box, terminal.sent) == ("", [])
    assert harness.events("user_message") == []
    state = entry.shared
    assert state is not None and (state.typed, state.echo, state.unconfirmed) == (None, None, None)


async def test_a_command_that_stays_all_the_same_is_taken_back_and_refused(
    harness: Harness,
) -> None:
    terminal = Completing(needed=9)
    await refused_and_gone(harness, terminal)
    assert terminal.entered == 2


@pytest.mark.parametrize("shown", ["/tidy", "/ti[iss\ndy"])
async def test_only_a_hint_behind_the_command_is_worth_a_second_enter(
    harness: Harness, shown: str
) -> None:
    """The bare command, and a hint at the end of a row the command goes on after."""
    terminal = Completing(needed=9)
    terminal.shown = lambda: shown  # type: ignore[method-assign]
    await refused_and_gone(harness, terminal)
    assert terminal.entered == 1


async def test_words_typed_behind_a_completed_command_are_neither_sent_nor_deleted(
    harness: Harness,
) -> None:
    class Typing(Completing):
        def _press(self, data: str) -> None:
            super()._press(data)
            if data == typist.ENTER:
                self.idle_for = 0.0

    terminal = Typing("12")
    entry = await harness.attach(terminal)

    assert await refusal(harness, "tidy") == ("conflict", typist.UNSENT)

    assert (terminal.box, terminal.sent, terminal.entered) == ("/tidy ", [], 1)
    assert harness.events("user_message") == []
    assert entry.shared is not None and entry.shared.unconfirmed is not None


async def test_a_question_that_came_up_gets_no_second_enter(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    terminal = Completing()
    await harness.attach(terminal)
    asking = property(lambda state: terminal.entered > 0)
    monkeypatch.setattr(SharedState, "asking", asking)

    assert await refusal(harness, "tidy") == ("conflict", typist.ANSWER_FIRST)

    assert (terminal.box, terminal.entered) == ("", 1)


async def test_what_a_command_brings_never_comes_before_its_bubble(harness: Harness) -> None:
    """Its row can be read, and the answer behind it, while the box is still looked at."""

    class Quick(BoxTerminal):
        async def keys(self, data: str, clear: bool = False) -> Any:
            state = await super().keys(data, clear)
            if data == typist.ENTER:
                assert await harness.hub.shared.typed_command(entry, "/tidy") is True
                await entry.channel.emit("assistant_text", block_id="a1", text="done")
            return state

    entry = await harness.attach(Quick(in_turn=False))

    await run(harness, "tidy")

    kinds = [frame["event"]["kind"] for frame in harness.frames if "event" in frame]
    assert kinds[-2:] == ["user_message", "assistant_text"]
    assert kinds.count("user_message") == 1
