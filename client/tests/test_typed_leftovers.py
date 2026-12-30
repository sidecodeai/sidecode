"""Letters of a command that stay in the prompt box (A80).

The device takes a line it cannot send back out of the box. Where it cannot, because the person
has opened a view in front of the box, typed behind the line, or because one Backspace takes less
than it was counted for, nothing more is typed until the letters are gone: a rename or `/exit`
would be sent as their end.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from rc_client.agents.claude import initialize
from rc_client.errors import RcError
from rc_client.sessions import typist
from rc_client.sessions.attach import TurnHook
from rc_client.sessions.ptys import TerminalSilent, TerminalState
from tests.test_claude_command_lists import answered
from tests.test_rename_claude_typed import ask
from tests.test_typed_commands import COMPACT, FAMILY, TIDY, refusal, run
from tests.test_typist import Harness, _until
from tests.test_typist_in_turn import BoxTerminal, screen

NAME = f"{typist.RENAME_COMMAND} New name{typist.ENTER}"
# What an empty prompt box may show, in grey: the screen's text does not tell it from typed words.
HINT = 'Try "fix the test in src/app.ts"'


@pytest.fixture
async def harness(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    async def asked(*argv: str, **how: Any) -> Any:
        return answered(TIDY, COMPACT)

    monkeypatch.setattr(initialize, "run_helper", asked)
    monkeypatch.setattr(typist, "REDRAW_TIMEOUT", 0.3)
    monkeypatch.setattr(typist, "HUMAN_SLACK", 0.1)
    monkeypatch.setattr(typist, "QUIET_SECONDS", 0.2)
    monkeypatch.setattr(typist, "CONFIRM_TIMEOUT", 0.3)
    built = Harness(tmp_path)
    built.attachment.claude_version = "2.1.358"
    yield built
    built.close()


class Viewing(BoxTerminal):
    """The person opens the transcript view as the device's letters land in the prompt box."""

    def __init__(self) -> None:
        super().__init__(in_turn=False)
        self.view = False
        self.hint = ""

    def _press(self, data: str) -> None:
        if not self.view and data == typist.REDRAW:
            self.drawn += screen(self.box or self.hint, self.conversation)
        elif not self.view:
            super()._press(data)
        elif data == typist.REDRAW:
            self.drawn = screen(None, "the transcript").replace(typist.HIGHLIGHT, " ")
        if data.startswith("/tidy"):
            self.used(view=True)

    def used(self, *, view: bool = False, box: str | None = None) -> None:
        """The person presses a key, and is still from then on."""
        self.view, self.pressed = view, time.monotonic()
        self.box = self.box if box is None else box

    async def state(self) -> TerminalState:
        self.idle_for = time.monotonic() - getattr(self, "pressed", 0.0)
        return await super().state()

    async def screen(self) -> TerminalState:
        self.idle_for = time.monotonic() - getattr(self, "pressed", 0.0)
        return await super().screen()


async def still() -> None:
    await asyncio.sleep(typist.QUIET_SECONDS + 0.05)


def letters(terminal: BoxTerminal) -> list[str]:
    """What was typed into the terminal, without the keys that only draw the screen anew."""
    return [data for data in terminal.typed if data != typist.REDRAW]


async def left_behind_a_view(harness: Harness) -> tuple[Any, Viewing]:
    terminal = Viewing()
    entry = await harness.attach(terminal)
    assert await refusal(harness, "tidy", "notes") == ("conflict", typist.BUSY)
    assert terminal.box == "/tidy notes"
    # The view was opened a while before the device gave up, and its key is not a later one.
    await still()
    return entry, terminal


def dialled(harness: Harness, pid: int) -> Any:
    """A bridge's registration, made before the one there was is gone."""
    again = type(harness.attachment)()
    again.pid, again.claude_version = pid, harness.attachment.claude_version
    return again


async def rename_refused(harness: Harness) -> tuple[str, str]:
    with pytest.raises(RcError) as caught:
        await harness.hub.set_options(ask("New name"))
    return caught.value.code, caught.value.message


async def quits(harness: Harness, entry: Any, terminal: BoxTerminal) -> bool:
    return await typist.Typist(entry, terminal, harness.hub.shared).exit()


async def test_nothing_is_typed_behind_the_letters_a_view_hid(harness: Harness) -> None:
    entry, terminal = await left_behind_a_view(harness)

    assert await rename_refused(harness) == ("conflict", typist.UNSENT)
    assert await quits(harness, entry, terminal) is False
    assert letters(terminal) == ["/tidy notes"]


@pytest.mark.parametrize("box", ["/tidy notes", "/tidy no", "see /tidy notes too", "/ti", "/"])
async def test_closing_the_view_leaves_them_there(harness: Harness, box: str) -> None:
    """The key that closed it is the person's, and says nothing of what the box holds."""
    entry, terminal = await left_behind_a_view(harness)
    terminal.used(box=box)
    await still()

    assert await rename_refused(harness) == ("conflict", typist.UNSENT)
    assert await refusal(harness, "compact") == ("conflict", typist.UNSENT)
    assert await quits(harness, entry, terminal) is False
    assert (letters(terminal), terminal.box) == (["/tidy notes"], box)


async def test_a_view_that_is_still_open_is_a_busy_terminal(harness: Harness) -> None:
    entry, terminal = await left_behind_a_view(harness)
    terminal.used(view=True)
    await still()

    assert await rename_refused(harness) == ("conflict", typist.BUSY)
    assert await quits(harness, entry, terminal) is False


async def test_a_turn_an_app_s_message_begins_leaves_them_there(harness: Harness) -> None:
    """The channel hands such a message over beside the prompt box."""
    entry, terminal = await left_behind_a_view(harness)
    terminal.view = False
    await harness.hub.attach_turn(TurnHook("sess-1", "prompt", prompt_kind="ours"))
    await harness.hub.shared.tick(entry, running=True)
    await harness.hub.attach_turn(TurnHook("sess-1", "stop"))
    await harness.hub.shared.tick(entry, running=False)

    assert await rename_refused(harness) == ("conflict", typist.UNSENT)
    assert await quits(harness, entry, terminal) is False
    assert letters(terminal) == ["/tidy notes"]


async def test_a_turn_the_letters_went_in_with_lets_the_device_type(harness: Harness) -> None:
    entry, terminal = await left_behind_a_view(harness)
    terminal.view, terminal.box = False, ""
    await harness.hub.shared.tick(entry, running=True)
    await harness.hub.shared.tick(entry, running=False)

    assert await quits(harness, entry, terminal) is True


@pytest.mark.parametrize("hint", ["", HINT, "run /compact", "/compact"])
async def test_once_the_person_has_cleared_them_the_device_types_again(
    harness: Harness, hint: str
) -> None:
    """The slash in the words an empty box shows is not the start of the command."""
    entry, terminal = await left_behind_a_view(harness)
    terminal.used(box="")
    terminal.hint = hint
    await still()

    renaming = asyncio.create_task(harness.hub.set_options(ask("New name")))
    await _until(lambda: NAME in terminal.typed)
    await harness.hub.shared.title_seen(entry, "New name")
    await renaming
    assert entry.shared.unconfirmed is None
    assert await quits(harness, entry, terminal) is True


async def test_a_bridge_that_registers_again_finds_them_there(harness: Harness) -> None:
    """The process is the same, and so is its prompt box; that of another one is its own."""
    entry, terminal = await left_behind_a_view(harness)
    terminal.view = False
    before = entry.shared

    await harness.hub.attach_registered(dialled(harness, before.attachment.pid))
    assert entry.shared is not before
    assert await rename_refused(harness) == ("conflict", typist.UNSENT)
    assert await quits(harness, entry, terminal) is False
    assert (letters(terminal), terminal.box) == (["/tidy notes"], "/tidy notes")

    await harness.hub.attach_registered(dialled(harness, pid=999))
    assert entry.shared.unconfirmed is None


async def test_an_exit_is_not_typed_behind_an_unconfirmed_rename(harness: Harness) -> None:
    class Stuck(BoxTerminal):
        def _press(self, data: str) -> None:
            super()._press(data.removesuffix(typist.ENTER) if len(data) > 1 else data)

    terminal = Stuck(in_turn=False)
    entry = await harness.attach(terminal)
    assert (await rename_refused(harness))[0] == "timeout"

    assert await quits(harness, entry, terminal) is False
    assert terminal.typed == [NAME]


async def test_a_letter_too_many_for_the_count_is_remembered(harness: Harness) -> None:
    """A box that takes back less with one Backspace than the count allows for."""
    terminal = BoxTerminal(box="half a draft ", in_turn=False)
    entry = await harness.attach(terminal)

    assert await refusal(harness, "tidy", FAMILY) == ("conflict", typist.UNSENT)

    left = terminal.box.removeprefix("half a draft ")
    assert left and f"/tidy {FAMILY}".startswith(left)
    assert entry.shared is not None and entry.shared.unconfirmed is not None
    assert entry.shared.unconfirmed.letters == left
    assert await quits(harness, entry, terminal) is False


async def test_a_line_that_was_taken_back_whole_leaves_the_terminal_free(harness: Harness) -> None:
    terminal = BoxTerminal(box="half a draft ", in_turn=False)
    entry = await harness.attach(terminal)
    assert await refusal(harness, "tidy", "请整理") == ("conflict", typist.UNSENT)
    assert terminal.box == "half a draft "

    terminal.box = ""
    await run(harness, "tidy", "notes")

    assert entry.shared is not None and entry.shared.unconfirmed is None
    assert terminal.sent == ["/tidy notes"]


async def test_letters_a_silent_terminal_may_have_taken_are_remembered(harness: Harness) -> None:
    class Silent(BoxTerminal):
        async def keys(self, data: str, clear: bool = False) -> TerminalState:
            state = await super().keys(data, clear)
            if data.startswith("/tidy"):
                raise TerminalSilent()
            return state

    terminal = Silent(in_turn=False)
    entry = await harness.attach(terminal)
    assert (await refusal(harness, "tidy", "notes"))[0] == "conflict"

    assert await rename_refused(harness) == ("conflict", typist.UNSENT)
    assert await quits(harness, entry, terminal) is False
    assert letters(terminal) == ["/tidy notes"]
