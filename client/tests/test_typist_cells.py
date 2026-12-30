"""Walking Claude Code's model picker as it is really drawn: only the cells that change.

What makes it hard to read was seen on 2.1.358. The mark of the command menu stood where the
picker's belongs. In a narrow window a model with a longer description makes the picker a line
higher, so the mark of the row before stands where the next row's belongs. The row that is ticked
keeps its colour, so only its mark is drawn. A dot that stood there already is left out, and so is
every letter of a name that the conversation under the picker had in the same place. A low window
shows some of the rows and counts the others, and the mark of a list that scrolls stays in its cell.
"""

from __future__ import annotations

from typing import Any

import pytest

from rc_client.channel.screen import Screen
from rc_client.sessions import typist
from tests.test_typist import PICKER_ROWS, Harness
from tests.test_typist_in_turn import BoxTerminal, change, harness, refusal, working

__all__ = ["harness"]

HEIGHT = 16
MARK = typist.HIGHLIGHT
Cell = tuple[str, str]
MODELS = list(typist.MODEL_ROWS)
# Whether the window is narrow, what stood there, and whether the highlight goes round.
WINDOWS = {
    "narrow": (True, "menu", True),
    "wide": (False, "menu", True),
    "narrow-over-nothing": (True, "", True),
    "wide-over-nothing": (False, "", True),
    "narrow-over-a-conversation": (True, "words", True),
    "narrow-with-ends": (True, "menu", False),
}


def cells(text: str, colour: str = "") -> list[Cell]:
    return [(character, colour) for character in text]


def differences(before: list[list[Cell]], after: list[list[Cell]]) -> bytes:
    """What the CLI writes to turn one screen into the other."""
    out = ["\x1b[H"]
    down = 0
    for old, new in zip(before, after, strict=True):
        wide = max(len(old), len(new))
        old, new = (line + cells(" " * (wide - len(line))) for line in (old, new))
        changed = [column for column in range(wide) if old[column] != new[column]]
        if changed:
            out.append(f"\r\x1b[{down}B" if down else "\r")
            down = 0
        for column in changed:
            if column - 1 not in changed:
                out.append(f"\x1b[{column + 1}G")
            out.append(f"\x1b[{new[column][1]}m{new[column][0]}")
        down += 1
    return "".join(out).encode()


class CellTerminal(BoxTerminal):
    """A Claude Code whose picker goes through the proxy's own reading of the screen."""

    def __init__(self, ticked: int, window: str, room: int = 9, **known: Any) -> None:
        super().__init__(**known)
        self.row = self.ticked = ticked
        # How many rows the window has room for, and how many stand above those it shows.
        self.room = room
        self.above = 0
        self.narrow, self.under, self.round = WINDOWS[window]
        self.extra = 0
        self.output = Screen()
        self.grid: list[list[Cell]] = []

    async def keys(self, data: str, clear: bool = False) -> Any:
        if clear:
            self.output.reset()
        was = self.showing
        steps = [data]
        if was == "model" and data[:1] == "\x1b" and data != typist.ESCAPE:
            steps = [data[at : at + 3] for at in range(0, len(data), 3)]
        for step in steps[:-1]:
            self._press(step)
            self._paint()
        state = await super().keys(steps[-1], clear)
        if was != "model" and self.showing == "model":
            self.extra = 0
            self.grid = self._under()
        self._paint()
        return state

    def _press(self, data: str) -> None:
        ends = {typist.UP: 1, typist.DOWN: len(self.labels)}
        if self.showing == "model" and self.round and self.row == ends.get(data):
            self.row = len(self.labels) + 1 - self.row
        else:
            super()._press(data)

    def _paint(self) -> None:
        if self.showing == "model":
            shown = self._picker()
            self.output.feed(differences(self.grid, shown))
            self.grid = shown

    def _on_the_last_lines(self, lines: list[list[Cell]]) -> list[list[Cell]]:
        return [[] for _ in range(HEIGHT - len(lines))] + lines

    def _under(self) -> list[list[Cell]]:
        """The screen before Enter: a menu whose mark is on the picker's line, or a conversation
        that has every third letter of the picker where the picker has it."""
        screen = self._picker()
        if self.under == "words":
            return [
                [("x" if at % 3 else letter, "") for at, (letter, _) in enumerate(line)]
                for line in screen
            ]
        line = next(at for at, line in enumerate(screen) if (MARK, "34") in line)
        before: list[list[Cell]] = [[] for _ in range(HEIGHT)]
        before[line] = cells(f"  {MARK}", "34") if self.under else []
        return before

    def _picker(self) -> list[list[Cell]]:
        # A picker that has grown stays as high as it is.
        self.extra = max(self.extra, int(self.narrow and self.row == len(self.labels)))
        self.above = min(self.row - 1, max(self.above, self.row - self.room))
        below = max(0, len(self.labels) - self.above - self.room)
        lines = [cells("  Select model", "1"), []]
        lines += [cells(f"    \u2191 {self.above} more")] * (self.above > 0)
        for number, label in list(enumerate(self.labels, start=1))[self.above :][: self.room]:
            here, ticked = number == self.row, number == self.ticked
            colour = "32" if ticked else "34" if here else ""
            tick = cells(" \u2714", "32") if ticked else []
            mark = cells(f"  {MARK if here else ' '} ", "34" if here else "")
            lines.append(mark + cells(f"{number}. ") + cells(label, colour) + tick)
        # The last row's description is as much longer as the count under the others takes.
        lines += [cells(f"    \u2193 {below} more" if below else "")] * (
            below > 0 or self.room == 1
        )
        notes = [cells(f"  What row {self.row} is for")]
        notes += [cells("  and what it costs")] * self.extra
        return self._on_the_last_lines([*lines, [], *notes, cells("  s to use this session only")])

    def _drawn(self) -> str:
        return self.output.text() if self.showing == "model" else super()._drawn()


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(typist, "POLL_INTERVAL", 0.01)


@pytest.mark.parametrize("window", WINDOWS)
@pytest.mark.parametrize("ticked", range(1, len(PICKER_ROWS) + 1))
@pytest.mark.parametrize("model", MODELS)
async def test_every_model_is_reached_from_every_other(
    harness: Harness, model: str, ticked: int, window: str
) -> None:
    terminal = CellTerminal(ticked, window)
    await working(harness, terminal)

    assert (await change(harness, model=model))["model"] == model

    assert terminal.applied_model == PICKER_ROWS[MODELS.index(model)]
    assert not terminal.escaped_turn


@pytest.mark.parametrize("room", [4, 3, 2])
@pytest.mark.parametrize("ticked", range(1, len(PICKER_ROWS) + 1))
@pytest.mark.parametrize("model", MODELS)
async def test_every_model_is_reached_in_a_low_window(
    harness: Harness, model: str, ticked: int, room: int
) -> None:
    terminal = CellTerminal(ticked, "narrow", room)
    await working(harness, terminal)

    assert (await change(harness, model=model))["model"] == model

    assert terminal.applied_model == PICKER_ROWS[MODELS.index(model)]
    assert not terminal.escaped_turn


async def test_a_window_with_room_for_one_row_is_left_as_it_was(harness: Harness) -> None:
    """The mark never leaves its cell, so nothing says which row it is on."""
    terminal = CellTerminal(1, "narrow", room=1)
    await working(harness, terminal)

    assert await refusal(harness, model="sonnet") == ("conflict", typist.REFUSED)

    assert (terminal.showing, terminal.applied_model) == ("none", None)
    assert not terminal.escaped_turn


OWN = "Sonnet 4.5"


class OwnRow(CellTerminal):
    """Started with `--model claude-sonnet-4-5`, which has a row of its own under the others."""

    def __init__(self, window: str, room: int = 9) -> None:
        super().__init__(len(PICKER_ROWS) + 1, window, room)
        self.labels = (*PICKER_ROWS, OWN)


@pytest.mark.parametrize(
    ("window", "room"), [*((window, 9) for window in WINDOWS), ("narrow", 4), ("wide", 4)]
)
@pytest.mark.parametrize("model", MODELS)
async def test_a_model_of_the_persons_own_is_not_taken_for_the_row_of_its_name(
    harness: Harness, model: str, window: str, room: int
) -> None:
    terminal = OwnRow(window, room)
    await working(harness, terminal)

    assert (await change(harness, model=model))["model"] == model

    assert terminal.applied_model == PICKER_ROWS[MODELS.index(model)]
    assert not terminal.escaped_turn


async def test_the_row_of_the_persons_own_never_stands_in_for_the_other(harness: Harness) -> None:
    terminal = OwnRow("wide")
    terminal.labels = (*PICKER_ROWS[:3], "Other", PICKER_ROWS[4], OWN)
    await working(harness, terminal)

    assert await refusal(harness, model="sonnet") == ("conflict", typist.REFUSED)

    assert (terminal.showing, terminal.applied_model) == ("none", None)


class Mapped(CellTerminal):
    """The person's environment sends Opus to another Opus, and Haiku to a Sonnet."""

    def __init__(self, ticked: int, window: str) -> None:
        super().__init__(ticked, window)
        self.labels = (
            PICKER_ROWS[0],
            "Opus 5.6  Custom Opus model (claude-opus-5-6[1m])",
            *PICKER_ROWS[2:4],
            "Sonnet 4.5  Custom Haiku model (claude-sonnet-4-5)",
        )


@pytest.mark.parametrize("window", ["wide", "narrow"])
@pytest.mark.parametrize("ticked", range(1, len(PICKER_ROWS) + 1))
@pytest.mark.parametrize("model", MODELS)
async def test_a_name_sent_to_another_model_is_found_by_what_its_row_says(
    harness: Harness, model: str, ticked: int, window: str
) -> None:
    terminal = Mapped(ticked, window)
    await working(harness, terminal)

    assert (await change(harness, model=model))["model"] == model

    assert terminal.applied_model == terminal.labels[MODELS.index(model)]


class LateTerminal(CellTerminal):
    """One that is busy with a long answer: it draws that first, and a step some looks later."""

    LOOKS = 9

    def __init__(self, ticked: int) -> None:
        super().__init__(ticked, "narrow")
        self.late: list[tuple[list[str], int]] = []

    async def keys(self, data: str, clear: bool = False) -> Any:
        opened = self.showing == "model"
        if not opened or data[:1] != "\x1b" or data == typist.ESCAPE:
            self._catch_up()
            return await super().keys(data, clear)
        if clear:
            self.output.reset()
        self.output.feed(b"\r\nthe answer goes on\r\n")
        self.typed.append(data)
        self.late.append(([data[at : at + 3] for at in range(0, len(data), 3)], self.LOOKS))
        return await self.state()

    async def screen(self) -> Any:
        self.late = [(steps, looks - 1) for steps, looks in self.late]
        if self.late and self.late[0][1] <= 0:
            self._catch_up()
        return await super().screen()

    def _catch_up(self) -> None:
        for steps, _ in self.late:
            for step in steps:
                self._press(step)
                self._paint()
        self.late = []


@pytest.mark.parametrize("ticked", range(1, len(PICKER_ROWS) + 1))
@pytest.mark.parametrize("model", MODELS)
async def test_a_busy_terminal_is_waited_for(harness: Harness, model: str, ticked: int) -> None:
    terminal = LateTerminal(ticked)
    await working(harness, terminal)

    assert (await change(harness, model=model))["model"] == model

    assert terminal.applied_model == PICKER_ROWS[MODELS.index(model)]


def test_the_picker_is_found_without_its_title() -> None:
    """The conversation had most of those letters in the same place, and a list of its own."""
    drawn = """
  1. Haiku, to look things up
  3. Opus, for the plan
  Se  ct  od l
  Your      is the default for new sess ons. For other models, use --model.
  1. Default (recommended) \u2714  Use the default model
  2. Opus                     Opus 5.6
  3  F ble                    Fable 5.2
  4. Sonnet                   Sonnet 5.6
  5. Haiku                    Haiku 5.5
"""
    assert typist.read_picker(drawn).rows == dict(enumerate(typist.MODEL_ROWS.values(), 1))


async def test_a_picker_that_cannot_be_read_is_closed(harness: Harness) -> None:
    class Unreadable(CellTerminal):
        def _drawn(self) -> str:
            foot = "s to use this session only · enter to save"
            return foot if self.showing == "model" else super()._drawn()

    terminal = Unreadable(1, "narrow")
    await working(harness, terminal)

    assert await refusal(harness, model="opus") == ("conflict", "the model picker did not open")

    assert (terminal.showing, terminal.escaped_turn) == ("none", False)


async def test_the_terminal_of_these_tests_leaves_out_what_the_real_one_does(
    harness: Harness,
) -> None:
    terminal = CellTerminal(4, "narrow")
    for key in (*typist.MODEL_COMMAND, typist.ENTER):
        await terminal.keys(key)
    opened = typist.read_picker(terminal._drawn())
    assert (len(opened.rows), opened.current) == (len(PICKER_ROWS), None)

    await terminal.keys(typist.DOWN, clear=True)
    assert "Haiku" in terminal._drawn()
    assert MARK not in terminal._drawn()

    await terminal.keys(typist.UP, clear=True)
    assert MARK in terminal._drawn()
    assert typist.read_picker(terminal._drawn()).current is None


# What the proxy read of a picker opened in a turn, over the answer that was being written.
OVER_AN_ANSWER = f"""
  6 of the answer. The models, by use:
  1. Haiku, to look things up
  4. Open questions go to Opus
{MARK} Fable
▔▔▔▔ Set model to Haiku 5.5 for this session only ▔
Select model
Your pick is the default for new sessions. For other
m dels, use --model.
  1. Defaul  (recommended) Use the default model
(currently Opus 5.6)
  2. Opus             Opus 5.6
3  F ble Fable 5.2
{MARK} 4 Sonn t Sonnet 5.6
 5. Haiku ✔                Haiku 5.5
Fastest f r quick answers · $0.10/$0.50 per Mtok
Select model by the work it is for.
  2. Haiku, to look things up
  3. Open the file
"""


def test_a_picker_over_an_answer_is_read_with_letters_missing() -> None:
    rows = dict(enumerate(typist.MODEL_ROWS.values(), start=1))
    assert typist.read_picker(OVER_AN_ANSWER).rows == rows


# What the proxy read of the picker in twenty rows, on the last row of five.
LOW_WINDOW = f"""
Select model
Your pick is the default for new sessions. For other models, use
--model.
    \u2191 2 more
3. F ble Fable 5.2 · For your toughest
                              challenges · $8/$40 per Mtok
    4. Sonnet                   Sonnet 5.6 · Most efficient for
simpler tasks · $2/$10 per Mtok
  {MARK} 5. Haiku \u2714 Haiku 5.5 · Fastest for quick
s to  se this session only · enter to save · esc to cancel
"""


def test_the_rows_a_low_window_hides_are_known_by_their_order() -> None:
    picker = typist.read_picker(LOW_WINDOW)
    assert picker.rows == dict(enumerate(typist.MODEL_ROWS.values(), start=1))
    assert picker.current == "Haiku"


def test_a_list_in_the_answer_is_none_of_the_rows_a_low_window_hides() -> None:
    drawn = "Select model\n1. Default\n2. Opus\n3. Fable\n\u2193 2 more\n4. Opus\n5. Fable\n"
    assert typist.read_picker(drawn).rows == dict(enumerate(typist.MODEL_ROWS.values(), start=1))


@pytest.mark.parametrize(
    ("shown", "drawn"),
    [("\u2191 2 more", "\u2191 1 more"), ("4. Sonnet ", "4. Opus "), ("4. Sonnet ", "4. Other ")],
    ids=["miscounted", "another-order", "a-row-unread"],
)
def test_hidden_rows_that_do_not_fit_the_shown_ones_stay_unknown(shown: str, drawn: str) -> None:
    assert not {1, 2} & typist.read_picker(LOW_WINDOW.replace(shown, drawn)).rows.keys()


def test_the_number_tells_two_rows_of_one_name_apart() -> None:
    """The text under the picker had the same version in the same place."""
    row = f"  {MARK} 6. Sonnet \u2714 Newer version available"
    picker = typist.read_picker(f"Select model\n4. Sonn t Sonnet 5.6 · Most efficient\n{row}\n")
    assert (picker.rows, picker.here) == ({4: "Sonnet", 6: "Sonnet"}, 6)


@pytest.mark.parametrize(
    ("row", "label"),
    [
        ("Sonnet                   Sonnet 5.6 · Most efficient", "Sonnet"),
        ("Sonn t Sonn t 5.6 · Most efficient", "Sonnet"),
        ("Haiku H iku 5 astest for quick", "Haiku"),
        ("Opus (1M context) Opus 5 with 1M context", "Opus"),
        ("Default (recommended) ✔ Use the default model (currently Opus 5.6)", "Default"),
        ("Sonnet 4.5 ✔           Newer version available · select Sonnet", OWN),
        ("S nnet 4.5 ✔ Newer version available", OWN),
        ("Opus 4.8 (1M context) ✔ Your model", "Opus 4.8"),
    ],
)
def test_a_version_belongs_to_the_label_or_to_the_description(row: str, label: str) -> None:
    assert typist.read_picker(f"Select model\n  3. {row}\n").rows == {3: label}


def test_a_shorter_list_is_not_filled_up() -> None:
    drawn = "Select model\n1. Default\n2. Opus\n\u2193 2 more\n"
    assert typist.read_picker(drawn).rows == {1: "Default", 2: "Opus"}


def test_a_list_in_the_conversation_is_no_picker() -> None:
    text = "3. Open the file\n4. Son of the list\n  1 Default values stay\n  2 of 5 are done\n"
    assert typist.read_picker(text).rows == {}
