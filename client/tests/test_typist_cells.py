"""Walking Claude Code's model picker as it is really drawn: only the cells that change.

What makes the highlight unreadable was seen on 2.1.358. The mark of the command menu stood where
the picker's belongs. In a narrow window a model with a longer description makes the picker a line
higher, so the mark of the row before stands where the next row's belongs. The row that is ticked
keeps its colour, so only its mark is drawn. And a dot that stood there already is left out.
"""

from __future__ import annotations

from typing import Any

import pytest

from rc_client.channel.screen import Screen
from rc_client.sessions import typist
from tests.test_typist import PICKER_ROWS, Harness
from tests.test_typist_in_turn import BoxTerminal, change, harness, working

__all__ = ["harness"]

HEIGHT = 16
MARK = typist.HIGHLIGHT
Cell = tuple[str, str]
MODELS = list(typist.MODEL_ROWS)
# Whether the window is narrow, the command menu stood there, and the highlight goes round.
WINDOWS = {
    "narrow": (True, True, True),
    "wide": (False, True, True),
    "narrow-without-a-menu": (True, False, True),
    "wide-without-a-menu": (False, False, True),
    "narrow-with-ends": (True, True, False),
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

    def __init__(self, ticked: int, window: str, **known: Any) -> None:
        super().__init__(**known)
        self.row = self.ticked = ticked
        self.narrow, self.menu, self.round = WINDOWS[window]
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
            self.grid = self._menu()
        self._paint()
        return state

    def _press(self, data: str) -> None:
        ends = {typist.UP: 1, typist.DOWN: len(PICKER_ROWS)}
        if self.showing == "model" and self.round and self.row == ends.get(data):
            self.row = len(PICKER_ROWS) + 1 - self.row
        else:
            super()._press(data)

    def _paint(self) -> None:
        if self.showing == "model":
            shown = self._picker()
            self.output.feed(differences(self.grid, shown))
            self.grid = shown

    def _on_the_last_lines(self, lines: list[list[Cell]]) -> list[list[Cell]]:
        return [[] for _ in range(HEIGHT - len(lines))] + lines

    def _menu(self) -> list[list[Cell]]:
        """The screen before Enter, with the menu's mark on the line of the picker's."""
        screen = self._picker()
        line = next(at for at, line in enumerate(screen) if (MARK, "34") in line)
        before: list[list[Cell]] = [[] for _ in range(HEIGHT)]
        before[line] = cells(f"  {MARK}", "34") if self.menu else []
        return before

    def _picker(self) -> list[list[Cell]]:
        # A picker that has grown stays as high as it is.
        self.extra = max(self.extra, int(self.narrow and self.row == len(PICKER_ROWS)))
        lines = [cells("  Select model", "1"), []]
        for number, label in enumerate(PICKER_ROWS, start=1):
            here, ticked = number == self.row, number == self.ticked
            colour = "32" if ticked else "34" if here else ""
            tick = cells(" \u2714", "32") if ticked else []
            mark = cells(f"  {MARK if here else ' '} ", "34" if here else "")
            lines.append(mark + cells(f"{number}. ") + cells(label, colour) + tick)
        notes = [cells(f"  What {PICKER_ROWS[self.row - 1][:4]} is for")]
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
