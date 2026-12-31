"""Amendment A40: the device typing into an attached Claude Code terminal.

A Claude channel carries user text and nothing else, so a phone could never
change the model of a session running in a terminal, nor compact it. What it
can do instead is what the person would do: type `/model`, walk the picker with
the arrow keys and press `s`, which applies the choice to this session and
writes no settings file of theirs. The keystrokes go through the pseudo-terminal
the shim started the CLI inside (`rc_client.channel.pty`).

Three rules make that safe to do to somebody else's terminal.

- **Only into an idle terminal.** No turn, no dialog, an empty draft and a
  keyboard that has been still for two seconds; anything else is `conflict` and
  nothing is queued. A person mid-sentence must never have characters appear.
  A turn does not keep the model and the effort from being changed where the CLI
  takes the two commands in one (A79).
- **Never the argument form of a setting.** `/model opus` and `/effort low` apply at once
  but save the choice as the person's default. The pickers, confirmed with `s`,
  are the only route this file knows.
- **What the prompt box holds decides, where it can.** Counting keys cannot tell
  a box with text in it from one the person has emptied some other way. So the
  command is typed without its Enter first, and the CLI is asked to draw its
  screen again: Enter follows only when the box holds the command and nothing
  else. Otherwise the letters are taken back, and the person's own text is as it
  was. A question that comes up meanwhile waits while the box holds text, so that
  Enter never answers it (A79).
- **The transcript decides.** A script is done when the CLI has written the
  command and its answer, not when the keystrokes went out; until then the
  phone is told nothing and the session's `meta` says the old value. The
  answer is also what the session then says: where the model or the person's
  settings cap the effort, the CLI takes a lower level than the one asked for,
  and the session reports that one. During a turn the CLI writes neither row and
  says the answer on the screen only, so it is read there.

`/rename` (amendment A55) types an argument, because it saves nothing but the
session's own name. It keeps the idle gate, and what decides it is the
transcript too: the CLI's own `custom-title` row, not its wording. A name the
prompt box would read more into than text is never typed.

A command an app sends (amendment A80) is typed with what follows it, as one
line, into an idle terminal whose prompt box can be checked. What it does shows
in the conversation, so nothing is waited for, and a line that Enter would not
send as it stands is refused before a key is pressed.

Stopping a turn (amendment A42) is the one script those rules do not fit. Escape
is what the person would press, and a running turn is exactly when they want it
pressed, so it has no idle gate and waits for no confirmation: the CLI files
`[Request interrupted by user]` and the transcript reader ends the turn from
that (A32). What it does keep is the dialog rule — an approval or a question on
screen is answered, not escaped.

The usage-limit menu Claude Code may put up after a turn the limit stopped is
the one dialog the device answers itself (A63, `limit_dialog.py`). While it is
up, or looked for, or there and unreadable, no script here types anything.
"""

from __future__ import annotations

import asyncio
import itertools
import os
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..channel.versions import takes_settings_in_turn
from ..errors import RcError
from ..logging_setup import logger
from . import redraw
from .ptys import PtyLink, TerminalGone, TerminalSilent, TerminalState
from .rename import normalise

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .hub import SessionEntry
    from .shared import SharedControl

log = logger("rc_client.typist")

BUSY = "the terminal is busy; try again in a moment"
REFUSED = "the terminal did not take the change"
# What the prompt box holding somebody's text says (A79).
UNSENT = "the terminal's prompt holds unsent text; send it or clear it there first"
# What a rename that went unconfirmed says (A55): the keystrokes may have landed.
NOT_CONFIRMED = "the terminal did not confirm the new name"
# And what every script says after one, until the person has used the terminal.
UNCONFIRMED = (
    "a rename typed here was not confirmed and may still be in the prompt; use the terminal first"
)
# And one the device cannot type into at all: the CLI is open in a terminal whose
# keyboard is not the device's, so there is nothing to type a rename into.
NOT_TYPEABLE = "the session is open in a terminal this device cannot type into; rename it there"
# What a command says to a CLI whose prompt box cannot be checked before Enter (A80).
TOO_OLD = "this Claude Code is too old to be sent this command; update it on the computer"
# And what one says that would have to wait there (A85).
TOO_OLD_TO_WAIT = (
    "this Claude Code is too old to have a command wait its turn; update it on the computer"
)
# What a line says that fills more rows than the prompt box has in that window, which
# leaves no telling what else is in it (A80).
TOO_TALL = "the terminal's window is too small to check a line this long; make it shorter"
# What a Stop says while the CLI is waiting on the person (A42).
ANSWER_FIRST = "answer the prompt first"
# And every script while Claude Code's usage-limit menu may be on screen (A63).
LIMIT_MENU = "Claude Code is waiting at its usage-limit menu; answer that first"

# How still the keyboard has to be before the device types.
QUIET_SECONDS = 2.0
# How long a picker has to appear, and how often the screen is read.
PICKER_TIMEOUT = 2.0
POLL_INTERVAL = 0.1
# How many looks in a row have to find the same for a step to count as drawn.
SETTLED_AFTER = 4
# How long the CLI has to draw its screen again with the command in the prompt box.
REDRAW_TIMEOUT = 1.5
# How long the row of a change has to come before the screen is asked as well: a turn
# the device has not heard of yet keeps it from being written.
ROW_TIMEOUT = 1.5
# How long the transcript has to show the command and its answer. The mirror
# reads the file every two seconds, and once more the moment the wait begins,
# finding the transcript of a session that had none until now, so this is
# several passes.
CONFIRM_TIMEOUT = 8.0
# How long a typed command stays claimed, so its transcript row is known for
# ours however late the tailer gets to it.
ECHO_WINDOW = 30.0
# How much longer the row of an app's command is: Claude Code writes `/compact`'s
# only when the conversation has been summarised.
LATE_ECHO = 600.0
# How often a rename asks the transcript reader to look again while it waits,
# and how long the rows it leaves are still taken for its own once it is done.
RENAME_POLL = 0.4
RENAME_GRACE = 3.0
# How much later than it was, by the clocks of both ends, the person's last key has
# to be before it counts as a key since, and how many characters of a rename's text
# are looked for on the screen to tell whether it is still in the prompt box.
HUMAN_SLACK = 1.0
RESIDUE_CHARS = 12

UP = "\x1b[A"
DOWN = "\x1b[B"
LEFT = "\x1b[D"
RIGHT = "\x1b[C"
ESCAPE = "\x1b"
ENTER = "\r"
BACKSPACE = "\x7f"
# Ctrl+L: the CLI draws its whole screen again and changes nothing else.
REDRAW = "\x0c"
THIS_SESSION = "s"

MODEL_COMMAND = "/model"
EFFORT_COMMAND = "/effort"
COMPACT_COMMAND = "/compact"
RENAME_COMMAND = "/rename"
EXIT_COMMAND = "/exit"

# The longest line that is typed: the prompt box of a longer one cannot be read back.
MAX_LINE = 900
# How much of a line's end tells that the box holds it and shows no more than its end.
END_SHOWN = 60
# The kinds of character never typed: controls, both separators, halves of a character.
_UNTYPED = frozenset({"Cc", "Zl", "Zp", "Cs"})
# What is drawn as part of the character before it, beside the marks: the joiner that ties
# emoji together and the one that keeps letters apart, the skin tones, the letters that spell a
# flag's region, the vowels and finals of a taken-apart Hangul syllable, the vowel am of Thai and
# Lao, and the voiced marks of half-width katakana.
ZERO_WIDTH_JOINER = "\u200d"
_FLAG = re.compile("[\U0001f1e6-\U0001f1ff]")
_JOINING = re.compile(
    "[\u200c\u200d\U0001f3fb-\U0001f3ff\U000e0020-\U000e007f"
    "\u1160-\u11ff\ud7b0-\ud7fb\u0e33\u0eb3\uff9e\uff9f]"
)
# The first consonant of such a syllable, which takes another or a whole syllable to it.
_LEADING = re.compile("[\u1100-\u115f\ua960-\ua97c]")
_LED = re.compile("[\u1100-\u115f\ua960-\ua97c\uac00-\ud7a3]")
# The combining class of the sign that ties a consonant to the next one in the scripts of India.
VIRAMA = 9
# What stands for something pasted, which one Backspace may take whole.
_PASTED = re.compile(
    r"\[(?:Image #\d+|(?:Pasted text|\u2726 Team setup guide) #\d+(?: \+\d+ lines?)?"
    r"|\.\.\.Truncated text #\d+ \+\d+ lines\.\.\.)\]"
)

# What the CLI prints when it has taken the change, matched loosely: the rest
# of the sentence says where it was saved, which is what we are avoiding.
MODEL_CONFIRMS = "set model"
_MODEL_TAKEN = re.compile(r"set model to `?(.+?)`?(?: for this session| \(saved|$)", re.MULTILINE)
# How the answer for the first row goes on behind the name of its model, `Opus 5.6 (default)`.
FIRST_ROW = "(default)"
_MODEL_NAME = re.compile(r"^[a-z]+[\d.]*")
# The lines it shows for the two during a turn, but for the model's own name and
# the level (A79).
MODEL_SHOWN = ("Set model to", "for this session only")
EFFORT_SHOWN = ("Set effort level to", "(this session only)")
# Every answer to `/effort` names it, and says which level it set: the one asked
# for, or the nearest one the model or the person's settings allow. A slider that
# stops short says so the first way below, a cap in their settings the second
# ("… exceeds the cap …; set to 'high' instead"), and that level is what the
# session then reports.
EFFORT_CONFIRMS = "effort"
_EFFORT_TAKEN = re.compile(r"set effort level to ([a-z]+)|set to '([a-z]+)' instead")

# Our model ids against the words the picker draws. The rows carry more than
# the name ("Opus (1M context)", "Default (recommended)"), so only the first
# word is matched.
MODEL_ROWS = {
    "default": "Default",
    "opus": "Opus",
    "fable": "Fable",
    "sonnet": "Sonnet",
    "haiku": "Haiku",
}
# The marker the TUI puts on the highlighted row (U+276F), written as an
# escape so nothing reflows it.
HIGHLIGHT = "\u276f"
# How the prompt box opens, which a message in the conversation does not, and the start
# of the rules above and below it.
BOX_MARKER = f"{HIGHLIGHT}\u00a0"
RULE = "\u2500" * 3
_NAMES = "|".join(MODEL_ROWS.values())
# A row of the picker, as the full frame draws it: `1. Default (recommended)`.
_ROW = re.compile(rf"(\d)\.[ \t]+(({_NAMES})\b.*)")
# The same row with letters missing, where the picker was drawn over other text; it is looked for
# under the picker's title alone, since a list in the conversation looks much the same.
_WORN_ROW = re.compile(rf"[ \t\u00a0]*{HIGHLIGHT}?[ \t\u00a0]*(\d)\.?[ \t]+(.*)")
# How many rows stand above and below the ones that a low window has room for.
_MORE = re.compile(r"[ \t\u00a0]*([\u2191\u2193])[ \t]*(\d+)[ \t]+more\b")
PICKER_TITLE = "Select model"
PICKER_HINT = "Your pick is the default for new sessions"
PICKER_FOOT = "s to use this session only"
# Where the highlight is. Moving it redraws that one row without its number
# (`> Opus (1M context)`), or in a narrow window without the dot alone (`> 5 Haiku`), so both are
# optional and the name decides.
_CURRENT = re.compile(rf"{HIGHLIGHT}[ \t\u00a0]{{0,4}}(?:(\d)\.?[ \t]{{0,4}})?(({_NAMES})\b.*)")
# The version in the label of a row of the person's own (`Sonnet 4.5`, for a CLI started with
# `--model`), which stands beside the CLI's own row of that name. What a row says of its model names
# it first, and a size in brackets is no version.
_VERSION = re.compile(r"([^\d(]*)(\d+(?:\.\d+)*)(?![\w.])")
# What the CLI writes behind a row that the person's environment gave another model
# (`ANTHROPIC_DEFAULT_OPUS_MODEL`), whose label is that model's: `Opus 5.6  Custom Opus model`.
_CUSTOM = re.compile(rf"\bCustom ({_NAMES}) model\b")
# A row whose label was drawn, marked or not. The line under the rows may name a model as well.
_LABEL = re.compile(
    rf"^[ \t\u00a0]*{HIGHLIGHT}?[ \t\u00a0]*(?:\d\.?[ \t]+)?({_NAMES})\b", re.MULTILINE
)

# The slider's levels, left to right. Claude Code 2.1.278 drew one more past
# them; 2.1.299 draws these five, fewer for a model whose effort is capped, and
# keeps Ultracode apart as a toggle on Tab, which the device never presses. Both
# stop at their ends, so the walk is "all the way left, then right to the level
# asked for", and a capped slider stops short, which its answer then says.
EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max")
EFFORT_STEPS = 6
# What only the open slider draws, old and new. The TUI rewrites only the cells
# that changed and the screen text marks each jump with one space, so a word the
# screen already half showed reads "se sion": any one of these whole will do.
EFFORT_HINTS = ("\u2190/\u2192 to adjust", "s for this session only", "Smarter", "Ultracode")
# The last line of the picker and of the slider, new and old.
DIALOG_FEET = (PICKER_FOOT, EFFORT_HINTS[1])
# On a conversation with cached history the CLI asks once more before it
# switches ("Switch model? … 1. Yes, switch to … 2. No, go back"), with the yes
# row highlighted. A fresh session never asks, so a scratch-home check never
# meets it. Enter takes the highlighted yes. 2.1.299 asks the same about a new
# effort level, under a title of its own. A permission prompt takes Enter for a
# yes as well, so the title alone, which a reply may hold, is not the question:
# one of its answers has to stand within so many lines under it. Letters may be
# missing from any line, so the line under the title will do for it.
SWITCH_PROMPT = "Switch model?"
EFFORT_PROMPT = "Change effort level?"
PROMPT_REASON = "Your next response will be slower"
PROMPT_ANSWERS = ("Yes, switch to", "No, go back")
_ANSWER_ROW = re.compile(rf"[ \t\u00a0]*{HIGHLIGHT}?[ \t\u00a0]*(?:\d\.?)?[ \t]*(.*)")
QUESTION_LINES = 10
PROMPT_TIMEOUT = 1.5
# How long the CLI has to draw what an Escape leads to.
CLOSE_WAIT = 0.3


class MayHaveRun(TerminalSilent):
    """The terminal went silent once Enter was pressed, so the command may be running (A85)."""


@dataclass(slots=True)
class Unconfirmed:
    """Text of the device's that may be in the prompt box still (A55, A80).

    Enter may not have submitted a rename nobody confirmed, and a command's letters
    cannot always be taken back. Whatever the device types next would land after
    them. The terminal is not the device's to type into until the person has used
    it, a turn has started or the attachment has ended; no key is sent to clean up.
    A key of theirs may have closed a view in front of the box and no more, and a turn
    may have begun without the box, so where the box can be read it is looked at for
    `letters` then, the command's `name` or more of it (`_kept`). `human_at` is when
    the person last touched the keyboard on the monotonic clock, as far as the device
    could tell: the proxy counts only their keys, never the device's own.
    """

    human_at: float
    name: str
    letters: str
    said: str = UNCONFIRMED

    def moved(self, idle_for: float) -> bool:
        """Whether the person has used the keyboard since, given how long it has been quiet."""
        return time.monotonic() - idle_for > self.human_at + HUMAN_SLACK


@dataclass(slots=True)
class TypedCommand:
    """A command the device typed, waiting for the transcript to say it ran.

    `confirms` is what the CLI's own answer says; a command typed for an app,
    whose outcome is in the conversation and which only needs its row claimed,
    leaves it empty. `done` gets the whole answer, lower case,
    or `None` when the CLI said something else or the script gave up. A rename
    is `by_title`: what it waits for is the CLI's `custom-title` row, and `done`
    gets the name that row carries (A55). `bubble` shows an app the command it
    sent, once, when the first of its row and its script tells that it ran, and
    `aliases` are the other names its row may have (A80). `passed` is set when a
    turn begins and its row has not come, or when Claude Code's own record says it
    has been idle since `entered_ms`, when its Enter was pressed (A85).
    """

    command: str
    confirms: str = ""
    done: asyncio.Future[str | None] | None = None
    seen: bool = False
    by_title: bool = False
    bubble: Callable[[], Awaitable[object]] | None = None
    aliases: Sequence[str] = ()
    passed: bool = False
    entered_ms: int | None = None
    expires_at: float = field(default_factory=lambda: time.monotonic() + ECHO_WINDOW)

    @property
    def expired(self) -> bool:
        return time.monotonic() >= self.expires_at

    @property
    def under_way(self) -> bool:
        """Whether the CLI may be at it still, while its row has not come (A85)."""
        late = LATE_ECHO if self.command == COMPACT_COMMAND else 0.0
        return not self.passed and time.monotonic() < self.expires_at + late

    def echoed_by(self, command: str) -> bool:
        """Whether a row of `command` is this one's own (A80)."""
        ours = command in (self.command, *self.aliases)
        return ours and time.monotonic() < self.expires_at + LATE_ECHO

    async def show(self) -> None:
        bubble, self.bubble = self.bubble, None
        if bubble is not None:
            await bubble()

    def resolve(self, answer: str | None) -> None:
        if self.done is not None and not self.done.done():
            self.done.set_result(answer)


@dataclass(frozen=True, slots=True)
class Answer:
    """What the CLI said of a change: its row in the transcript, or what the screen names (A79)."""

    row: str = ""
    shown: list[str] = field(default_factory=list)

    @property
    def said(self) -> str:
        """The name of the model it gives: the last one shown, for the change before may be too."""
        if self.shown:
            return self.shown[-1]
        found = _MODEL_TAKEN.search(self.row)
        return found.group(1) if found is not None else ""


@dataclass(frozen=True, slots=True)
class Picker:
    """A numbered picker as the screen shows it, the row it is sitting on, by its label and by its
    number where that was drawn, and whether its title was drawn, without which the rows may be a
    list in the conversation. `custom` has the rows whose label is not the name they stand for."""

    rows: dict[int, str]
    current: str | None
    number: int | None = None
    titled: bool = False
    custom: dict[str, int] = field(default_factory=dict)

    @property
    def here(self) -> int | None:
        """The row it is sitting on: the number tells two rows of one name apart."""
        return self.number if self.number in self.rows else self.row_for(self.current)

    def row_for(self, name: str | None) -> int | None:
        if name is None:
            return None
        if name in self.custom:
            return self.custom[name]
        for number, label in self.rows.items():
            if label == name:
                return number
        return None


def read_picker(text: str) -> Picker:
    """Read the last state of a numbered picker out of the terminal's output.

    A TUI redraws, so the text holds every frame it has drawn: the last time a
    row was written is what is on screen now, and the last highlight marker is
    where the selection is. The conversation, which may hold a list of its own,
    stands over the picker's title, and an answer being written may be drawn
    after the picker: where the title was drawn, the rows are the first under it.
    """
    lines = text.splitlines()
    titles = [at for at, line in enumerate(lines) if _is_title(line)]
    if titles:
        under = lines[titles[-1] :]
        text = "\n".join(under)
        rows = _with_hidden(_rows_under_the_title(under), under)
        custom = _custom_rows(under)
    else:
        rows = {int(number): _label(name, line) for number, line, name in _ROW.findall(text)}
        custom = _custom_rows(lines)
    marked = _CURRENT.findall(text)
    number, line, name = marked[-1] if marked else ("", "", "")
    return Picker(
        rows=rows,
        current=_label(name, line) if name else None,
        number=int(number) if number else None,
        titled=bool(titles),
        custom={name: number for name, number in custom.items() if number in rows},
    )


def _custom_rows(lines: list[str]) -> dict[str, int]:
    """The row that stands for each name the person's environment sends to another model."""
    read = ((_WORN_ROW.match(line), _CUSTOM.search(line)) for line in lines)
    return {name.group(1): int(row.group(1)) for row, name in read if row and name}


def _label(name: str, line: str) -> str:
    """What a row is called: the name it begins with, and the version if that belongs to it.

    A description names the model once more, `Sonnet  Sonnet 5.6 · Most efficient`, so there are
    more letters before its version than the name has.
    """
    found = _VERSION.match(line)
    own = found is not None and sum(map(str.isalpha, found.group(1))) <= len(name)
    return f"{name} {found.group(2)}" if found is not None and own else name


def _is_title(line: str) -> bool:
    return redraw.is_only(line, PICKER_TITLE) or redraw.begins(line, PICKER_HINT)


def _rows_under_the_title(lines: list[str]) -> dict[int, str]:
    rows: dict[int, str] = {}
    for line in lines:
        if (more := _MORE.match(line)) and more.group(1) == "\u2193":
            # What is drawn behind it is the conversation's.
            break
        row = _WORN_ROW.match(line)
        name = redraw.likeliest(row.group(2), MODEL_ROWS.values()) if row is not None else None
        if row is not None and name is not None:
            rows.setdefault(int(row.group(1)), _label(name, row.group(2)))
    return rows


def _with_hidden(rows: dict[int, str], lines: list[str]) -> dict[int, str]:
    """The rows, and those a low window hides, by the order in which the CLI lists the models.

    Only where the rows it shows stand in that order and, with the hidden ones it counts, are
    enough for the whole of it. The highlight is read on a row before it is taken in any case.
    """
    more = {found.group(1): int(found.group(2)) for line in lines if (found := _MORE.match(line))}
    order = dict(enumerate(MODEL_ROWS.values(), start=1))
    above, below = more.get("\u2191", 0), more.get("\u2193", 0)
    last = above + len(rows)
    in_order = all(order.get(number, name) == name for number, name in rows.items())
    if in_order and sorted(rows) == list(range(above + 1, last + 1)) and last + below >= len(order):
        return order | rows
    return rows


@dataclass(frozen=True, slots=True)
class Step:
    """What the CLI drew for a step of the highlight.

    `current` is the row drawn with the mark, `named` every row whose label was drawn, and
    `marked` whether a mark was drawn at all.
    """

    current: str | None
    named: frozenset[str]
    marked: bool

    def left(self, row: str, onto: str) -> bool:
        """Whether the highlight went from one row onto the other: the one it leaves is drawn
        again, and the one it comes to with the mark, but for the row that is ticked."""
        return self.current == onto or (self.current is None and self.named == {row.split()[0]})


def read_step(text: str) -> Step:
    return Step(
        current=read_picker(text).current,
        named=frozenset(_LABEL.findall(text)),
        marked=HIGHLIGHT in text,
    )


def asks(text: str, question: str) -> bool:
    """Whether the CLI asks to confirm a change: the question, and one of its answers under it."""
    lines = [line for line in text.splitlines() if line.strip()]
    return any(
        (redraw.is_only(line, question) or redraw.begins(line, PROMPT_REASON))
        and any(_is_answer(under) for under in lines[at + 1 : at + 1 + QUESTION_LINES])
        for at, line in enumerate(lines)
    )


def _is_answer(line: str) -> bool:
    row = _ANSWER_ROW.match(line)
    return row is not None and any(redraw.begins(row.group(1), one) for one in PROMPT_ANSWERS)


def dialog_last(text: str, opened: bool = False) -> bool:
    """Whether a dialog of a script's is the last that was drawn: a picker, the slider, a question.

    A rule stands over what takes its place: the prompt box, or a permission prompt that has been
    waiting behind the dialog. One that was `opened` before the text began needs no more than that
    no rule was drawn.
    """
    lines = text.splitlines()
    ruled = [at for at, line in enumerate(lines) if line.startswith(RULE)]
    drawn = lines[ruled[-1] + 1 :] if ruled else lines
    under = "\n".join(drawn)
    return (
        (opened and not ruled)
        or any(_is_title(line) for line in drawn)
        or _shows(under, DIALOG_FEET)
        or any(asks(under, question) for question in (SWITCH_PROMPT, EFFORT_PROMPT))
    )


def _shows(text: str, marks: tuple[str, ...]) -> bool:
    """Whether the screen shows any of these: whole, or as a line with letters missing."""
    lines = text.splitlines()
    return any(mark in text or any(redraw.begins(line, mark) for line in lines) for mark in marks)


def model_taken(said: str, asked: str, label: str) -> str:
    """The model an answer to `/model` names: the one asked for, or the one of ours it is instead.

    `label` is what the chosen row was called, which may be another model's. The first row is
    answered as `Opus 5.6 (default)`. A name that is none of ours says nothing against the choice:
    the person's environment may send any of them to a model of its own. Nor does one that a narrow
    window cut, `Opus 5.6…`, against what it may have gone on to say.
    """
    letters, own = _letters(said).lower(), _letters(label).lower()
    answer = letters.removesuffix(redraw.CUT)
    cut = answer != letters
    named = [choice for choice, name in MODEL_ROWS.items() if redraw.begins(answer, name)]
    if _of_first_row(answer):
        named.insert(0, "default")
    elif named and cut:
        named.append("default")
    fits = answer.startswith(own) or (cut and own.startswith(answer))
    return asked if not named or asked in named or fits else named[0]


def _of_first_row(answer: str) -> bool:
    """Whether an answer goes on behind the model's name as the first row's does."""
    behind = _MODEL_NAME.sub("", answer)
    last = behind[max(behind.rfind("("), 0) :]
    return FIRST_ROW[:-1] in answer or redraw.is_part(last, FIRST_ROW)


def effort_taken(answer: str) -> str:
    """The level an `/effort` answer says the CLI set, which has to be one we know."""
    found = _EFFORT_TAKEN.search(answer)
    level = (found.group(1) or found.group(2)) if found is not None else None
    if level is None or level not in EFFORT_ORDER:
        raise RcError("conflict", REFUSED)
    return level


def typeable(name: str) -> bool:
    """Whether a name can be typed after `/rename ` without the prompt box reading more into it.

    `@` opens the box's file completion, where Enter may pick a suggestion
    instead of ending the line, and a trailing backslash makes Enter insert a
    newline. Neither has been seen on a screen here: the box is known to do
    both, and a rename is not worth finding out. The name has been through
    `sessions.rename.normalise`, so it holds no control character that could
    end the line early.
    """
    return "@" not in name and not name.endswith("\\")


def untypeable(line: str) -> str | None:
    """Why a command's line cannot be typed as it is, or None where it can (A80).

    A line break or a control character would end it early or press a key. Enter behind a
    backslash inserts a line break, and behind the start of a file's or an emoji's name it takes
    a row of the menu that opened for it, as seen on Claude Code 2.1.358.
    """
    last = line.split()[-1]
    if any(unicodedata.category(character) in _UNTYPED for character in line):
        return "a command typed into the terminal is one line without control characters"
    if len(line) > MAX_LINE:
        return f"a command typed into the terminal has at most {MAX_LINE} characters"
    if line.endswith("\\"):
        return "a command typed into the terminal cannot end in a backslash"
    if last.startswith("@") or (last.startswith(":") and any(map(str.isalpha, last))):
        return f"a command typed into the terminal cannot end in {last[0]} and a name"
    return None


def _letters(text: str) -> str:
    """What a line and the box holding it have in common.

    The box breaks a long line where it likes, and composes an accent with its letter.
    """
    return "".join(unicodedata.normalize("NFC", text).split())


def presses(line: str) -> int:
    """How many backspaces take a typed line back, never more: a further one is somebody's letter.

    The prompt box deletes what is drawn as one character at once, an accent with its letter or
    an emoji of several parts. Where scripts or versions differ in that, this is the lower count.
    """
    drawn = 0
    before = ""
    for character in _PASTED.sub("#", line):
        extends = unicodedata.category(character)[0] == "M" or _JOINING.match(character)
        pair = _FLAG.match(before) and _FLAG.match(character)
        tied = before == ZERO_WIDTH_JOINER or (before and unicodedata.combining(before) == VIRAMA)
        led = _LEADING.match(before) and _LED.match(character)
        if not (extends or pair or tied or led):
            drawn += 1
        if extends and tied:
            continue
        # The third letter of a row of flags begins the second flag.
        before = "" if pair else character
    return drawn


def _start_of(name: str) -> str:
    """The first words of a typed `/rename <name>`, as `_letters` has them."""
    return _letters(f"{RENAME_COMMAND}{name}")[: len(RENAME_COMMAND) + RESIDUE_CHARS]


def may_hold(screen: str, name: str) -> bool:
    """Whether a typed `/rename <name>` may still be in the prompt box: its start is on screen.

    A wrapped line and the box's own borders break the text up, so the spaces
    are left out and only the first words are looked for. The command it echoes
    into the conversation looks the same, and counts too: nothing says which
    it is, and the cost of being wrong that way is a keystroke from the person.
    """
    return _start_of(name) in _letters(screen)


def _kept(box: str, name: str, letters: str) -> str:
    """What a prompt box still shows of the typed `letters`, which the person may have shortened.

    An empty box may show words of Claude Code's own (`Try "..."`), and a "/" in them begins every
    command: a start shorter than the command's name counts only where the box shows nothing else.
    """
    held = _letters(box)
    starts = (letters[:end] for end in range(len(letters), 0, -1))
    kept = next((start for start in starts if start in held), "")
    return kept if kept == held or len(kept) >= len(name) else ""


def prompt_box(screen: str) -> str | None:
    """What the prompt box holds in the last full redraw, or None where there is no box.

    The box stands under the conversation, between two rules, and opens with the
    marker and a no-break space. A question or a menu takes its place, and shell
    mode has another marker.
    """
    held: str | None = None
    lines = [line for line in screen.splitlines() if line.strip()]
    for above, line in enumerate(lines[1:]):
        if not (lines[above].startswith(RULE) and line.startswith(BOX_MARKER)):
            continue
        rest = itertools.takewhile(lambda text: not text.startswith(RULE), lines[above + 2 :])
        held = "\n".join([line.removeprefix(BOX_MARKER), *rest]).strip()
    return held


def completed(held: str, command: str) -> bool:
    """Whether the box holds a command Enter only completed: a space, and a hint of its words.

    Claude Code draws the hint a space further on, `/fix  [issue] [priority]`, in whatever words the
    command's own head has for it.
    """
    return re.match(rf"{re.escape(command)}\s{{2,}}\S", held) is not None


def still_there(held: str, command: str) -> bool:
    """Whether the box holds a command Enter should have taken, with a hint behind it or none.

    Where the command fills the row, the hint stands at the end of that, before its last letters.
    """
    box, letters = _letters(held), _letters(command)
    begun = os.path.commonprefix([box, letters])
    return begun != "" and box.endswith(letters[len(begun) :])


def level_shown(said: list[str], asked: str) -> str:
    """The level the CLI says it took: the one asked for, unless a cap lowered it."""
    levels = [level for one in said if (level := one.removesuffix(redraw.CUT)) in EFFORT_ORDER]
    return levels[-1] if levels and asked not in levels else asked


class Typist:
    """One script of keystrokes into one terminal, from one request."""

    def __init__(self, entry: SessionEntry, link: PtyLink, control: SharedControl) -> None:
        self.entry = entry
        self.link = link
        self.control = control
        # Whether a turn runs beside the script (A79); whether the script has run a command
        # that opens a dialog; and whether that dialog was seen and is up still.
        self._in_turn = False
        self._ran = False
        self._opened = False
        # The claim of a command of the session's, which is told when its Enter is pressed (A85).
        self._claim: TypedCommand | None = None
        # When the keyboard was last known to be still, before the script's first key.
        self._still_at = time.monotonic()

    # --------------------------------------------------------------- scripts

    async def set_model(self, choice: str) -> None:
        """`/model`, walk to the row, `s`: this session only, nothing saved."""
        name = MODEL_ROWS.get(choice)
        if name is None:
            raise RcError("bad_request", f"unknown model for claude: {choice}")
        await self._settings_gate()
        pending = self.control.expect(self.entry, MODEL_COMMAND, MODEL_CONFIRMS)
        try:
            await self._enter(MODEL_COMMAND)
            label = await self._walk_to(name)
            await self._apply()

            def fits(said: str) -> bool:
                return model_taken(said, choice, label) == choice

            answer = await self._answered(pending, MODEL_SHOWN, fits, SWITCH_PROMPT)
        except RcError:
            await self._give_up(pending)
            raise
        taken = model_taken(answer.said, choice, label)
        await self.entry.channel.set_meta(model=taken)
        if taken != choice:
            raise RcError("conflict", REFUSED)

    async def set_effort(self, level: str) -> None:
        """`/effort`, all the way left, right to the level, `s`.

        The session reports the level the CLI's answer names, which a capped
        model, or a cap in the person's settings, makes lower than the one asked
        for. A turn that runs goes on at the old level and the next message is the
        first at the new one, so what the turn's rows still say is not taken for
        the session's (A79).
        """
        if level not in EFFORT_ORDER:
            raise RcError("bad_request", f"unknown effort for claude: {level}")
        await self._settings_gate()
        pending = self.control.expect(self.entry, EFFORT_COMMAND, EFFORT_CONFIRMS)
        try:
            await self._enter(EFFORT_COMMAND)
            await self._wait_for_text(EFFORT_HINTS, "the effort slider did not open")
            self._opened = True
            await self._press(LEFT * EFFORT_STEPS + RIGHT * EFFORT_ORDER.index(level), clear=False)
            await self._apply()

            def fits(said: str) -> bool:
                return said == level

            answer = await self._answered(pending, EFFORT_SHOWN, fits, EFFORT_PROMPT)
            if answer.shown:
                taken = level_shown(answer.shown, level)
                self.control.set_ahead(self.entry, taken)
            else:
                taken = effort_taken(answer.row)
        except RcError:
            await self._give_up(pending)
            raise
        await self.entry.channel.set_meta(effort=taken)

    async def command(
        self, line: str, bubble: Callable[[], Awaitable[object]], aliases: Sequence[str] = ()
    ) -> None:
        """A command of the session's, with what follows it: its row in the transcript is our echo.

        What it does is the CLI's to show, so nothing is waited for (A80). `bubble` draws it, once.
        `aliases` are its other names: the CLI may complete it to one of them, and records it by
        that one.
        """
        name = line.partition(" ")[0]
        names = [name, *(f"/{alias}" for alias in aliases)]
        reason = untypeable(line)
        if reason is not None:
            raise RcError("bad_request", reason)
        if self._checkable:
            await self._idle()
        elif name == COMPACT_COMMAND:
            await self._gate()
        else:
            raise RcError("unsupported", TOO_OLD)
        pending = self._claim = self.control.expect_echo(self.entry, names, bubble)
        try:
            await self._enter(line, names if line == name else ())
        except RcError as exc:
            # The row of one that may have run can still come, and is this one's then.
            if not isinstance(exc, MayHaveRun):
                self.control.unclaim(self.entry, pending)
            raise
        await pending.show()

    def can_wait(self) -> None:
        """Refuse to have a command wait where the prompt box cannot be read (A85).

        Whatever has its place when the command's turn comes would take the letters and the Enter.
        """
        if not self._checkable:
            raise RcError("unsupported", TOO_OLD_TO_WAIT)

    async def at_the_prompt(self) -> None:
        """Refuse where something else has the prompt box's place, a picker left open say (A85).

        `command` looks at the box only when its letters are in it. One whose turn has come is
        tried again and again, and nobody is there to see what the letters do in a dialog.
        """
        self.can_wait()
        await self._idle()
        if await self._box() is None:
            raise RcError("conflict", BUSY)

    async def rename(self, name: str) -> str:
        """`/rename <name>`: the name the CLI took, from its own `custom-title` row (A55).

        The argument form, which A40 forbids for `/model` because it saves the
        person's default: `/rename` saves nothing but this session's name, and
        has no picker to walk. The caller has checked that the name is
        `typeable`. The codes say what is known. A busy terminal, or one that
        may hold the text of an earlier rename, is `conflict` and nothing is
        typed; one the device cannot reach is `unsupported`; one that goes quiet
        before anything is typed is `timeout`. Once the keys have gone, no
        confirmation is `timeout` as well, and the terminal is looked at for the
        text, because Enter may not have submitted it. No Escape follows a
        script that opened no dialog.
        """
        if normalise(name) != name:
            # Text that becomes keystrokes holds no control character: one could end the line.
            raise RcError("bad_request", "the name must be normalised before it is typed")
        try:
            await self._gate()
        except TerminalGone as exc:
            raise RcError("unsupported", NOT_TYPEABLE) from exc
        except TerminalSilent as exc:
            raise RcError("timeout", exc.message) from exc
        pending = self.control.expect(self.entry, RENAME_COMMAND, by_title=True)
        self.control.quiet_for(self.entry, CONFIRM_TIMEOUT + RENAME_GRACE)
        try:
            await self.link.keys(f"{RENAME_COMMAND} {name}{ENTER}", clear=True)
        except TerminalGone as exc:
            self.control.unclaim(self.entry, pending)
            raise RcError("unsupported", NOT_TYPEABLE) from exc
        except RcError as exc:
            self.control.unclaim(self.entry, pending)
            await self._check_for_text(name)
            raise RcError("timeout", NOT_CONFIRMED) from exc
        return await self._named(pending, name)

    async def exit(self) -> bool:
        """A61: `/exit`, which is how the person quits the CLI, into an idle terminal.

        Only a CLI with no turn, no dialog and nothing in its prompt box is quit this
        way: words in the box would be sent ahead of the command, and Enter would
        answer the dialog. False means it was not typed, and the caller ends the CLI
        another way.
        """
        state = self.entry.shared
        if state is None or not state.injectable or state.asking or state.limit is not None:
            return False
        try:
            await self._nothing_left()
            terminal = await self.link.state()
            if terminal.draft > 0:
                return False
            await self.link.keys(EXIT_COMMAND + ENTER, clear=True)
        except RcError:
            return False
        return True

    async def interrupt(self) -> None:
        """A42: Escape, which is how a turn is stopped in that terminal.

        No idle gate: the point of Stop is a terminal that is not idle, and
        one Escape on Claude Code does not clear a half-typed line (it asks
        first). A dialog is the exception — it is answered, not escaped. What
        counts as a turn is `busy`, the same thing the apps are shown: an
        injection whose row has not reached the transcript yet is the CLI's
        turn already. With no turn at all there is nothing to stop. Escape on
        the usage-limit menu would answer it, so it is never pressed while the
        menu may be up (A63).
        """
        state = self.entry.shared
        if state is None:
            raise RcError("conflict", "the session is no longer attached")
        asking = state.limit is not None and state.limit.asks
        if state.approvals or state.question is not None or asking:
            raise RcError("conflict", ANSWER_FIRST)
        if not state.busy:
            return
        if state.limit is not None:
            raise RcError("conflict", LIMIT_MENU)
        await self.link.keys(ESCAPE)

    # ----------------------------------------------------------------- gates

    async def _gate(self) -> None:
        """Nothing is typed into a terminal somebody else is using, or a menu is up in (A63)."""
        if (await self._idle()).draft > 0:
            raise RcError("conflict", UNSENT)

    async def _idle(self) -> TerminalState:
        """The gate without the count of keys, for a line the prompt box is checked for (A79).

        A CLI whose turn is over can be asking all the same: a sub-agent in the
        background wants an approval. Its dialog would take the letters and the Enter.
        """
        state = self.entry.shared
        if state is not None and state.limit is not None:
            raise RcError("conflict", LIMIT_MENU)
        if state is not None and state.asking:
            raise RcError("conflict", ANSWER_FIRST)
        if state is None or not state.injectable:
            raise RcError("conflict", BUSY)
        return await self._quiet()

    async def _settings_gate(self) -> None:
        """The gate of the model and the effort, which a turn under way need not keep shut (A79)."""
        state = self.entry.shared
        if state is None or not self._checkable:
            await self._gate()
            return
        if state.limit is not None:
            raise RcError("conflict", LIMIT_MENU)
        if state.asking:
            raise RcError("conflict", ANSWER_FIRST)
        if not state.settable:
            raise RcError("conflict", BUSY)
        self._in_turn = state.busy
        self._ran = self._opened = False
        await self._quiet()

    @property
    def _checkable(self) -> bool:
        """Whether the prompt box can be read before Enter, and a setting typed during a turn."""
        state = self.entry.shared
        return state is not None and takes_settings_in_turn(state.attachment.claude_version)

    @property
    def _asking(self) -> bool:
        state = self.entry.shared
        return state is not None and state.asking

    async def _quiet(self) -> TerminalState:
        """The terminal's state, with nobody at the keyboard and no text of ours left in it."""
        await self._nothing_left()
        terminal = await self.link.state()
        if terminal.idle_for < QUIET_SECONDS:
            raise RcError("conflict", BUSY)
        self._still_at = time.monotonic()
        return terminal

    def _disturbed(self, terminal: TerminalState) -> bool:
        """Whether the person has used the keyboard since the script began."""
        return terminal.idle_for < time.monotonic() - self._still_at + HUMAN_SLACK

    async def _alone(self) -> None:
        """Refuse to go on in a dialog where the person has used the keyboard since.

        Their key may have moved the highlight, answered a question or closed the dialog, and `s` or
        Enter would then choose another model, save one as their default or land in the prompt box.
        """
        if self._disturbed(await self.link.state()):
            raise RcError("conflict", BUSY)

    async def _press(self, data: str, clear: bool = True) -> None:
        """Press a key in the script's dialog, which nobody else has touched."""
        await self._alone()
        await self.link.keys(data, clear=clear)

    async def _nothing_left(self) -> None:
        """Refuse while text of an earlier script may be in the prompt box (`Unconfirmed`)."""
        state = self.entry.shared
        left = state.unconfirmed if state is not None else None
        if state is None or left is None:
            return
        idle_for = (await self.link.state()).idle_for
        if not left.moved(idle_for):
            raise RcError("conflict", left.said)
        if self._checkable:
            held = await self._box() if idle_for >= QUIET_SECONDS else None
            if held is None:
                raise RcError("conflict", BUSY)
            if _kept(held, left.name, left.letters):
                raise RcError("conflict", UNSENT)
        state.unconfirmed = None

    async def _box(self) -> str | None:
        """What the prompt box holds once the screen is drawn anew, or None where none is seen."""
        await self.link.keys(REDRAW, clear=True)
        held: str | None = None
        deadline = time.monotonic() + REDRAW_TIMEOUT
        while held is None and time.monotonic() < deadline:
            await asyncio.sleep(POLL_INTERVAL)
            held = prompt_box((await self.link.screen()).text)
        return held

    async def _enter(self, command: str, names: Sequence[str] = ()) -> None:
        """Run a command, once the prompt box is seen to hold its line and nothing else (A79).

        The redraw shows the box as it is, so words of the person's, however they
        came there, are never sent with the command: its letters are taken back.
        `names` are those of a command of the session's that may take words and came without (A80).
        """
        checkable = self._checkable
        try:
            if checkable:
                await self._enter_checked(command)
            else:
                await self._run(command + ENTER)
            if checkable and names:
                await self._enter_completed(names)
        except TerminalSilent as exc:
            if checkable:
                self._leave(command, None)
            if self._ran:
                raise MayHaveRun(exc.message) from exc
            raise

    async def _run(self, keys: str) -> None:
        """Send the keys that end with Enter: from here on the command may have run."""
        self._ran = True
        if self._claim is not None:
            self._claim.entered_ms = self.control.clock()
        await self.link.keys(keys, clear=True)

    async def _enter_checked(self, command: str) -> None:
        began = time.monotonic()
        await self.link.keys(command)
        await self.link.keys(REDRAW, clear=True)
        held: str | None = None
        terminal: TerminalState | None = None
        while terminal is None or time.monotonic() < began + REDRAW_TIMEOUT:
            terminal = await self.link.screen()
            held = prompt_box(terminal.text)
            alone = held is not None and _letters(held) == _letters(command)
            if alone and not self._disturbed(terminal):
                await self._run(ENTER)
                return
            await asyncio.sleep(POLL_INTERVAL)
        if self._disturbed(terminal):
            held = await self._take_back_beside_theirs(command)
        else:
            await self._take_back(command, held)
        if self._asking:
            raise RcError("conflict", ANSWER_FIRST)
        long = len(command) > END_SHOWN
        if held is None and long and _letters(command[-END_SHOWN:]) in _letters(terminal.text):
            raise RcError("bad_request", TOO_TALL)
        theirs = held and _letters(held) != _letters(command)
        raise RcError("conflict", UNSENT if theirs else BUSY)

    async def _enter_completed(self, names: Sequence[str]) -> None:
        """Press Enter once more where the first only completed the command (A80).

        Claude Code does that to one whose head names its words (`arguments: [issue]`) and that
        came without any, and may give it another of its `names` then. The box held the command
        alone before, so what stands behind it now is the CLI's hint, unless the person has used the
        keyboard since. A command that stays in the box all the same is taken back, and refused, and
        so is one of a name nobody asked for.
        """
        for once_more in (True, False):
            held = await self._after_enter(names[0])
            if held is None or not held.startswith("/"):
                return
            name = max((name for name in names if still_there(held, name)), key=len, default=None)
            if self._disturbed(await self.link.state()):
                if name is None:
                    return
                self._leave(name, held)
                raise RcError("conflict", UNSENT)
            if once_more and name and completed(held, name) and not self._asking:
                await self._run(ENTER)
                continue
            # The name in the box may go on where ours ends; a Backspace too many finds it empty.
            stays = max(name or "", held.split()[0], key=len)
            await self._take_back(f"{stays} ", held)
            raise RcError("conflict", ANSWER_FIRST if self._asking else BUSY)

    async def _after_enter(self, command: str) -> str | None:
        """What the box holds once Enter was pressed; the bare command may only be not gone yet."""
        deadline = time.monotonic() + REDRAW_TIMEOUT
        held = await self._box()
        while _letters(held or "") == command and time.monotonic() < deadline:
            held = await self._box()
        return held

    async def _take_back_beside_theirs(self, command: str) -> str | None:
        """Take the letters back when the person has used the keyboard since; what the box held.

        A Backspace takes what was typed last. Where that is not the command, or
        cannot be seen, its letters stay in the box for the person to clear.
        """
        held = await self._box()
        if held is not None and _letters(held).endswith(_letters(command)):
            await self._take_back(command, held)
        else:
            self._leave(command, held)
        return held

    async def _take_back(self, command: str, before: str | None) -> None:
        """Take a line off the end of the box, which held `before`, and see whether all of it went.

        One Backspace for each letter is certain. Where one takes several, the count is the lower
        one (`presses`), and a letter or two may stay.
        """
        count = presses(command)
        await self.link.keys(BACKSPACE * count)
        if count == len(command):
            return
        held = await self._box()
        theirs = _letters(before or "").removesuffix(_letters(command))
        self._leave(command, None if held is None else _letters(held).removeprefix(theirs))

    def _leave(self, command: str, box: str | None) -> None:
        """Remember what stays of a command in the prompt box, or all of it where none is seen."""
        name, letters = _letters(command.partition(" ")[0]), _letters(command)
        left = letters if box is None else _kept(box, name, letters)
        state = self.entry.shared
        if state is not None and left:
            state.unconfirmed = Unconfirmed(time.monotonic(), name, left, UNSENT)
            log.warning("a typed command may still be in the prompt", pid=self.link.pid)

    async def _apply(self) -> None:
        """Press `s` in the open dialog, which closes it: the choice is this session's only."""
        await self._alone()
        self._opened = False
        await self.link.keys(THIS_SESSION, clear=True)

    async def _walk_to(self, name: str) -> str:
        """Move the highlight onto the row, make sure it landed there, and return the row's label.

        The CLI draws only the cells that change. So the highlight cannot be read where the mark
        falls on a cell that had one, such as the mark of the command menu the picker replaces, or
        where a longer row makes the picker a line higher; and the row that is ticked keeps its
        colour, and so its label is not drawn again. Another step then tells where it is.
        """
        picker = await self._wait_for_picker()
        self._opened = True
        target = picker.row_for(name)
        here = picker.here or await self._find_highlight(picker)
        if target is None or here is None:
            raise RcError("conflict", REFUSED)
        label = picker.rows[target]
        if target != here:
            key = DOWN if target > here else UP
            await self._press(key * abs(target - here))
            if (await self._highlighted(label)).current != label:
                await self._step_off_and_back(picker, target, key)
        return label

    async def _find_highlight(self, picker: Picker) -> int | None:
        """Move the highlight until it is drawn; the row it is on then.

        Down first, and up where that drew none: the last row may be the end, or the longer one.
        Then down once more: a low window that scrolled for the first step has room for both rows,
        and only one of them can be the ticked one.
        """
        for key in (DOWN, UP, DOWN, UP, UP):
            await self._press(key)
            here = picker.row_for((await self._highlighted()).current)
            if here is not None:
                return here
        return None

    async def _step_off_and_back(self, picker: Picker, target: int, back: str) -> None:
        """Make sure of a row whose highlight was not drawn, by way of the row it came from.

        `back` is the key that led there. A low window scrolls on that way, which leaves the mark
        where it is and so undrawn, but it still shows the row before.
        """
        beside, off = (target - 1, UP) if back == DOWN else (target + 1, DOWN)
        name, neighbour = picker.rows[target], picker.rows.get(beside)
        await self._press(off)
        if neighbour is None or not (await self._highlighted(neighbour)).left(name, neighbour):
            raise RcError("conflict", REFUSED)
        await self._press(back)
        landed = await self._highlighted(name)
        if not landed.marked or landed.current not in (None, name):
            raise RcError("conflict", REFUSED)

    async def _wait_for_picker(self) -> Picker:
        """The picker's rows, and its highlight where that was drawn.

        During a turn it has to be the picker for certain: its Escape would stop the turn."""
        deadline = time.monotonic() + PICKER_TIMEOUT
        before: dict[int, str] = {}
        while time.monotonic() < deadline:
            text = (await self.link.screen()).text
            # A picker that cannot be read is closed all the same.
            self._opened = self._opened or _shows(text, (PICKER_FOOT,))
            picker = read_picker(text)
            drawn = picker.rows and (picker.titled or not self._in_turn)
            if drawn and (picker.current is not None or picker.rows == before):
                return picker
            before = picker.rows
            await asyncio.sleep(POLL_INTERVAL)
        raise RcError("conflict", "the model picker did not open")

    async def _highlighted(self, on: str | None = None) -> Step:
        """What a step of the highlight drew: at once where it says the row, `on` if that is given,
        and otherwise when nothing more is drawn. An answer being written is drawn meanwhile as
        well, and says nothing of the step."""
        deadline = time.monotonic() + PICKER_TIMEOUT
        before, same = "", 0
        step = read_step(before)
        while time.monotonic() < deadline and same < SETTLED_AFTER:
            text = (await self.link.screen()).text
            step = read_step(text)
            if step.current is not None and on in (None, step.current):
                break
            drawn = step.marked or bool(step.named)
            same = same + 1 if drawn and text == before else 0
            before = text
            await asyncio.sleep(POLL_INTERVAL)
        return step

    async def _wait_for_text(self, needles: tuple[str, ...], failure: str) -> None:
        deadline = time.monotonic() + PICKER_TIMEOUT
        while time.monotonic() < deadline:
            if _shows((await self.link.screen()).text, needles):
                return
            await asyncio.sleep(POLL_INTERVAL)
        raise RcError("conflict", failure)

    async def _answered(
        self,
        pending: TypedCommand,
        sentence: tuple[str, str],
        fits: Callable[[str], bool],
        question: str,
    ) -> Answer:
        """Wait for the CLI to say that it took the change, and return its words.

        It may ask the `question` first: the yes row is the highlighted one, so Enter is the
        answer. A CLI that asks nothing is not waited on past the timeout.

        The rows are being written now, so the transcript is read at once rather than at the next
        pass; a session that had no transcript yet has one from this command on, and it is looked
        for as well. With a turn under way no row comes, and `sentence` on the screen is the
        answer (A79). A long answer being written can carry it out of what the proxy keeps within
        a second, so it is looked for from the first moment on. One that does not say what was asked
        for (`fits`) may be left from the change before, and waits for the time of the prompt.
        """
        future = pending.done
        prompted = time.monotonic() + PROMPT_TIMEOUT
        deadline = prompted + CONFIRM_TIMEOUT
        by_row = time.monotonic() if self._in_turn else prompted + ROW_TIMEOUT
        shown: list[str] = []
        while future is not None and (now := time.monotonic()) < deadline:
            self.control.read_soon()
            try:
                said = await asyncio.wait_for(asyncio.shield(future), timeout=POLL_INTERVAL)
            except TimeoutError:
                text = (await self.link.screen()).text
                if question and now < prompted and asks(text, question):
                    await self._press(ENTER)
                    question, shown = "", []
                    continue
                shown = redraw.between(text, *sentence) or shown
                if not self._checkable or now < by_row or not shown:
                    continue
                if any(map(fits, shown)) or now >= prompted:
                    self.control.unclaim(self.entry, pending)
                    return Answer(shown=shown)
                continue
            if said is not None:
                return Answer(row=said)
            break
        raise RcError("conflict", REFUSED)

    async def _named(self, pending: TypedCommand, name: str) -> str:
        """Wait for the `custom-title` row the CLI writes, and return the name it carries.

        The transcript is asked for again every `RENAME_POLL` rather than at the
        reader's own pace, so the wait is the CLI's and not the two-second tail.
        """
        future = pending.done
        if future is None:
            raise RcError("timeout", NOT_CONFIRMED)
        deadline = time.monotonic() + CONFIRM_TIMEOUT
        while time.monotonic() < deadline:
            self.control.read_soon()
            try:
                taken = await asyncio.wait_for(asyncio.shield(future), timeout=RENAME_POLL)
            except TimeoutError:
                continue
            if taken:
                return taken
            break
        self.control.unclaim(self.entry, pending)
        await self._check_for_text(name)
        raise RcError("timeout", NOT_CONFIRMED)

    async def _check_for_text(self, name: str) -> None:
        """After a rename nobody confirmed, look for its text in the prompt box, typing nothing.

        If it may be there, or the screen cannot be read, the terminal is marked
        `Unconfirmed` and the log says so once; `_gate` does the rest.
        """
        state = self.entry.shared
        if state is None:
            return
        try:
            seen = await self.link.screen()
        except RcError:
            human_at = time.monotonic()
        else:
            if not may_hold(seen.text, name):
                return
            human_at = time.monotonic() - seen.idle_for
        state.unconfirmed = Unconfirmed(human_at, RENAME_COMMAND, _start_of(name))
        log.warning(
            "a typed rename was not confirmed and may still be in the prompt", pid=self.link.pid
        )

    async def _give_up(self, pending: TypedCommand) -> None:
        """Close whatever is open and leave the terminal as it was found.

        Escape is for a dialog of the script's. With a turn under way it would stop the turn, so
        there the dialog has to have been seen, and where the person has used the keyboard since it
        has to be seen still, turn or none: theirs may have closed it, and a line of theirs begun a
        turn. The question about a change goes back to the picker, for another Escape.
        """
        self.control.unclaim(self.entry, pending)
        if not self._ran:
            return
        state = self.entry.shared
        in_turn = self._in_turn or (state is not None and state.busy)
        try:
            alone = not self._disturbed(await self.link.state())
            known = alone and (self._opened or not in_turn)
            if not known and not await self._dialog_is_up():
                return
            self._opened = False
            await self.link.keys(ESCAPE, clear=True)
            await asyncio.sleep(CLOSE_WAIT)
            if self._checkable and await self._dialog_is_up():
                await self.link.keys(ESCAPE)
        except RcError:
            log.warning("could not close the dialog the device opened", pid=self.link.pid)

    async def _dialog_is_up(self) -> bool:
        """Whether a dialog of the script's is on the screen for certain.

        It is the last that was drawn, and the screen drawn anew shows no prompt box: Ctrl+L does
        nothing while a dialog is open, a permission prompt as much as one of ours.
        """
        drawn = (await self.link.screen()).text
        return dialog_last(drawn, self._opened) and await self._box() is None
