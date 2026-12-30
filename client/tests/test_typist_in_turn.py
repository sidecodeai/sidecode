"""Changing the model and the effort while Claude Code works (A79).

The terminal here has a prompt box, as Claude Code 2.1.339 and later draw it on
Ctrl+L, and says what it took on the screen alone while a turn runs. What the
box looks like, and that nothing is written to the transcript meanwhile, was
seen on 2.1.358.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from rc_client.agents.claude import transcripts
from rc_client.channel.versions import takes_settings_in_turn
from rc_client.errors import RcError
from rc_client.sessions import redraw, typist
from rc_client.sessions.ptys import TerminalState
from tests.test_shared_control import FakeAttachment
from tests.test_typist import PICKER_ROWS, FakeTerminal, Harness, _until

RULE = "─" * 40
MARK = typist.HIGHLIGHT
COMMANDS = (typist.MODEL_COMMAND, typist.EFFORT_COMMAND)
OFFER = f"{MARK} /effort                     Set the model's effort level"


def screen(box: str | None, conversation: str = "⏺ working on it") -> str:
    """A full redraw: the conversation, then the prompt box between its rules."""
    held = "" if box is None else f"\n\n{MARK}\u00a0{box} \n\n{RULE}"
    return f"{conversation}\n\n{RULE}{held}\n\n⏸ manual mode on · esc to interrupt\n"


class BoxTerminal(FakeTerminal):
    """A Claude Code whose prompt box can hold somebody's text, and that may be in a turn."""

    def __init__(self, *, box: str = "", in_turn: bool = True, dialog: bool = False, **known: Any):
        super().__init__(**known)
        self.box = box
        self.in_turn = in_turn
        self.dialog = dialog
        self.conversation = "⏺ working on it"
        self.drawn = ""
        self.sent: list[str] = []
        self.escaped_turn = False
        self.capped: str | None = None
        self.said: str | None = None
        self.unmarked = False

    async def keys(self, data: str, clear: bool = False) -> TerminalState:
        if clear:
            self.drawn = ""
        return await super().keys(data, clear)

    def _press(self, data: str) -> None:
        if data == typist.ESCAPE and self.showing == "none":
            self.escaped_turn = self.in_turn
            return
        if self.dialog:
            return
        if self.showing != "none":
            before = (self.applied_effort, self.applied_model)
            super()._press(data)
            self.unmarked = self.unmarked and data not in (typist.DOWN, typist.UP)
            if (self.applied_effort, self.applied_model) != before:
                self._say()
        elif data == typist.REDRAW:
            self.drawn += screen(self.box, self.conversation)
        elif data == typist.ENTER:
            held, self.box = self.box, ""
            if held in COMMANDS:
                super()._press(held + typist.ENTER)
                # The mark of the menu that stood over the command is where the picker's belongs,
                # so it is not drawn again.
                self.unmarked = self.showing == "model"
            else:
                self.sent.append(held)
        elif set(data) == {typist.BACKSPACE}:
            self.box = self.box[: -len(data)]
        else:
            self.box += data
            self.drawn += data

    def _say(self) -> None:
        if not self.in_turn:
            return
        if self.applied_effort is not None:
            level = self.capped or self.applied_effort
            self.drawn += f"Set effort level to {level} (this session only): thinks for longer\n"
        else:
            self.drawn += f"Set m del to {self.said or self._named()} for this  ession only\n"

    def _named(self) -> str:
        """The model as the CLI says it: with its version, and with its place for the first row."""
        name, *rest = str(self.applied_model).split()
        own = rest[0] if rest and rest[0][0].isdigit() else "5.6"
        return "Opus 5.6 (default)" if name == "Default" else f"{name} {own}"

    def _drawn(self) -> str:
        dialog = super()._drawn() if self.showing != "none" else ""
        return self.drawn + (dialog.replace(MARK, " ") if self.unmarked else dialog)


@pytest.fixture
async def harness(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(typist, "PROMPT_TIMEOUT", 0.05)
    monkeypatch.setattr(typist, "REDRAW_TIMEOUT", 0.3)
    monkeypatch.setattr(typist, "PICKER_TIMEOUT", 0.3)
    monkeypatch.setattr(typist, "CONFIRM_TIMEOUT", 1.0)
    monkeypatch.setattr(typist, "ROW_TIMEOUT", 0.3)
    built = Harness(tmp_path)
    built.attachment.claude_version = "2.1.358"
    yield built
    built.close()


async def working(harness: Harness, terminal: FakeTerminal) -> Any:
    entry = await harness.attach(terminal)
    assert entry.shared is not None
    await harness.hub.shared.tick(entry, running=True)
    return entry


async def change(harness: Harness, **settings: str) -> dict[str, Any]:
    result = await harness.hub.set_options({"session_id": "sess-1", **settings})
    return dict(result["session"])


async def refusal(harness: Harness, **settings: str) -> tuple[str, str]:
    with pytest.raises(RcError) as caught:
        await change(harness, **settings)
    return caught.value.code, caught.value.message


# ---------------------------------------------------------------- the change


async def test_the_effort_is_changed_while_a_turn_runs(harness: Harness) -> None:
    terminal = BoxTerminal()
    entry = await working(harness, terminal)

    session = await change(harness, effort="max")

    right = typist.RIGHT * typist.EFFORT_ORDER.index("max")
    typed = ["/effort", typist.REDRAW, "\r", typist.LEFT * typist.EFFORT_STEPS + right, "s"]
    assert terminal.typed == typed
    assert (session["effort"], entry.session.state) == ("max", "running")
    assert entry.shared.typed is None
    assert not terminal.escaped_turn


async def test_the_model_is_changed_while_a_turn_runs(harness: Harness) -> None:
    terminal = BoxTerminal()
    await working(harness, terminal)

    session = await change(harness, model="opus")

    assert (terminal.applied_model, session["model"]) == (PICKER_ROWS[1], "opus")
    assert not terminal.escaped_turn


@pytest.mark.parametrize("model", list(typist.MODEL_ROWS))
@pytest.mark.parametrize("row", range(1, len(PICKER_ROWS) + 1))
async def test_a_picker_drawn_without_its_mark_is_walked_all_the_same(
    harness: Harness, row: int, model: str
) -> None:
    """Seen on 2.1.358: only the cells that change are drawn, and a menu's mark stood there."""
    terminal = BoxTerminal()
    terminal.row = row
    await working(harness, terminal)

    assert (await change(harness, model=model))["model"] == model

    label = next(name for name in PICKER_ROWS if name.startswith(typist.MODEL_ROWS[model]))
    assert terminal.applied_model == label
    assert not terminal.escaped_turn


async def test_a_picker_that_cannot_be_walked_is_closed_during_a_turn(harness: Harness) -> None:
    """Left open it would keep every later command out of the terminal."""

    class Stuck(BoxTerminal):
        def _press(self, data: str) -> None:
            super()._press(data)
            self.unmarked = self.showing == "model"

    terminal = Stuck()
    await working(harness, terminal)

    assert await refusal(harness, model="opus") == ("conflict", typist.REFUSED)

    assert terminal.typed[-1] == typist.ESCAPE
    assert (terminal.showing, terminal.escaped_turn) == ("none", False)


class Talkative(BoxTerminal):
    """An answer is being written fast, and the proxy keeps the end of what was drawn."""

    KEPT = 2

    def _say(self) -> None:
        super()._say()
        self.looks = 0

    async def screen(self) -> TerminalState:
        self.looks = getattr(self, "looks", 0) + 1
        if "Set " in self.drawn and self.looks > self.KEPT:
            self.drawn = "the answer goes on\n" * 40
        return await super().screen()


@pytest.mark.parametrize(
    "settings", [{"model": "opus"}, {"effort": "max"}], ids=["model", "effort"]
)
async def test_what_the_cli_said_is_read_before_the_answer_carries_it_away(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, settings: dict[str, str]
) -> None:
    monkeypatch.setattr(typist, "PROMPT_TIMEOUT", 1.0)
    await working(harness, Talkative())

    session = await change(harness, **settings)

    assert {key: session[key] for key in settings} == settings


async def test_what_the_cli_said_of_the_change_before_is_not_taken_for_this_one(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sentence stays on the screen for a while, and the next question is drawn with it."""
    monkeypatch.setattr(typist, "PROMPT_TIMEOUT", 0.5)

    class Reminding(BoxTerminal):
        async def screen(self) -> TerminalState:
            state = await super().screen()
            if self.showing in {"switch", "change"}:
                said = "Set effort level to low (this session only): quick\n"
                return TerminalState(state.draft, state.idle_for, said + state.text)
            return state

    terminal = Reminding(asks_to_switch=True)
    await working(harness, terminal)

    assert (await change(harness, effort="max"))["effort"] == "max"
    assert (terminal.applied_effort, terminal.showing) == ("max", "none")


async def test_another_model_than_the_one_asked_for_is_no_success(harness: Harness) -> None:
    """The session says what it runs, and the app is told that its change was not taken."""
    terminal = BoxTerminal()
    terminal.said = "Haiku 5.5"
    entry = await working(harness, terminal)

    assert await refusal(harness, model="sonnet") == ("conflict", typist.REFUSED)

    assert entry.session.model == "haiku"
    assert harness.events("meta")[-1]["model"] == "haiku"
    assert typist.ESCAPE not in terminal.typed


async def test_the_transcript_may_name_another_model_as_well(harness: Harness) -> None:
    terminal = BoxTerminal(in_turn=False)
    entry = await harness.attach(terminal)
    asked = asyncio.create_task(refusal(harness, model="sonnet"))
    await _until(lambda: terminal.applied_model is not None)
    said = "Set model to `Opus 5.6 (default)` for this session only"
    await harness.confirm(entry, "/model", said)

    assert await asyncio.wait_for(asked, timeout=2) == ("conflict", typist.REFUSED)
    assert entry.session.model == "default"


class Narrow(BoxTerminal):
    """A window of 32 columns, which ends the answer in the middle of its second half or before."""

    def _say(self) -> None:
        name = self.said or self._named()
        self.drawn += f"{f'Set model to {name} for this session only'[:27]}\u2026\n"


async def test_an_answer_a_narrow_window_cuts_is_the_change_asked_for(harness: Harness) -> None:
    """Seen on 2.1.358: `Set model to Opus 5.6 (defa...` for the first row."""
    terminal = Narrow()
    entry = await working(harness, terminal)

    assert (await change(harness, model="default"))["model"] == "default"

    assert terminal.drawn.endswith("Set model to Opus 5.6 (defa\u2026\n")
    assert entry.shared.typed is None


async def test_another_model_in_a_narrow_window_is_no_success(harness: Harness) -> None:
    terminal = Narrow()
    terminal.said = "Haiku 5.5"
    entry = await working(harness, terminal)

    assert await refusal(harness, model="default") == ("conflict", typist.REFUSED)
    assert entry.session.model == "haiku"


@pytest.mark.parametrize(
    ("said", "asked", "label", "taken"),
    [
        ("opus5.6(defa\u2026", "default", "Default", "default"),
        ("opus5.6(de", "default", "Default", "default"),
        ("opus5.6\u2026", "default", "Default", "default"),
        ("o\u2026", "default", "Default", "default"),
        ("opus5.6( efault)", "default", "Default", "default"),
        ("opus5.6d fault)", "default", "Default", "default"),
        ("opus5.6(1mcontext)(d\u2026", "default", "Default", "default"),
        ("opus5.6(1mcontext)", "default", "Default", "opus"),
        ("opus5.6(defa\u2026", "haiku", "Haiku", "default"),
        ("opus5.6\u2026", "haiku", "Haiku", "opus"),
        ("opus5.6\u2026", "opus", "Opus", "opus"),
        ("sonnet4\u2026", "haiku", "Sonnet 4.5", "haiku"),
        ("sonnet5\u2026", "haiku", "Sonnet 4.5", "sonnet"),
        ("Opus 5.6 (default)", "default", "Default", "default"),
        ("opus5.6(default)", "default", "Default", "default"),
        ("Default (Opus 5 with 1M context)", "default", "Default", "default"),
        ("Opus 5.6 (default)", "opus", "Opus", "opus"),
        ("Opus 5.6 (default)", "haiku", "Haiku", "default"),
        ("Opus 5.6", "default", "Default", "opus"),
        ("s nnet5.6", "sonnet", "Sonnet", "sonnet"),
        ("s nnet5.6", "haiku", "Haiku", "sonnet"),
        ("Sonnet 4.5", "haiku", "Sonnet 4.5", "haiku"),
        ("glm-5[1m] (default)", "default", "Default", "default"),
        ("glm-5", "opus", "Opus", "opus"),
        ("sonar-pro", "haiku", "Haiku", "haiku"),
        ("", "haiku", "Haiku", "haiku"),
    ],
)
def test_the_model_an_answer_names(said: str, asked: str, label: str, taken: str) -> None:
    assert typist.model_taken(said, asked, label) == taken


@pytest.mark.parametrize(
    ("row", "said"),
    [
        ("set model to `sonnet 5.6` for this session only", "sonnet 5.6"),
        (
            "set model to `opus 5.6 (default)` for this session only</local-command-stdout>",
            "opus 5.6 (default)",
        ),
        ("set model to `haiku 5.5` (saved as your default)", "haiku 5.5"),
        ("set model to haiku", "haiku"),
    ],
)
def test_the_name_in_the_row_of_an_answer(row: str, said: str) -> None:
    assert typist.Answer(row=row).said == said


SWITCH_QUESTION = f"""
Switch m del?
 Your next response will be slower
 and use more tokens
 This conversation is cached for the
 current model. Switching to
 Haiku 5.5 means the full history
 gets re-read.
{MARK} 1. Yes, sw tch to Haiku 5.5
   2. No, go back
"""


def test_the_question_about_switching_is_read_with_letters_missing() -> None:
    assert typist.asks(SWITCH_QUESTION, typist.SWITCH_PROMPT)
    effort = SWITCH_QUESTION.replace("Switch m del?", "Change ef ort level?")
    assert typist.asks(effort, typist.EFFORT_PROMPT)
    untitled = SWITCH_QUESTION.replace("Switch m del?", " w t    del?")
    assert typist.asks(untitled.replace("Yes, sw tch to", "  s  sw   h   "), typist.SWITCH_PROMPT)
    for title in ("Switch m del?", "Change ef ort level?"):
        assert not typist.asks(f"{title}\nIt is up to you.\n", typist.SWITCH_PROMPT)


@pytest.mark.parametrize(
    "reply",
    [
        "Switch model to the one you like best.",
        "Switch model?",
        "Switch model?\n  1. Yes\n  2. No",
        "Yes, switch to high",
        f"Do you want to proceed?\n{MARK} 1. Yes\n  2. No, and tell Claude what to do",
    ],
)
async def test_a_reply_about_switching_gets_no_enter(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, reply: str
) -> None:
    """A permission prompt may stand behind the picker, and Enter would allow it."""
    monkeypatch.setattr(typist, "PROMPT_TIMEOUT", 0.3)

    class Writing(BoxTerminal):
        async def screen(self) -> TerminalState:
            state = await super().screen()
            return TerminalState(state.draft, state.idle_for, f"{reply}\n{state.text}")

    terminal = Writing()
    await working(harness, terminal)

    assert (await change(harness, model="opus"))["model"] == "opus"
    assert (await change(harness, effort="max"))["effort"] == "max"
    assert [data for data in terminal.typed if data == typist.ENTER] == [typist.ENTER] * 2


async def test_a_list_in_the_reply_is_not_an_open_picker(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The picker did not open, and an Escape would stop the turn."""
    monkeypatch.setattr(typist, "PICKER_TIMEOUT", 0.4)

    class Closed(BoxTerminal):
        def _drawn(self) -> str:
            return "1. Haiku\n2. Opus\n" if self.showing == "model" else super()._drawn()

    terminal = Closed()
    await working(harness, terminal)

    assert await refusal(harness, model="opus") == ("conflict", "the model picker did not open")
    assert terminal.escaped_turn is False
    assert typist.ESCAPE not in terminal.typed


@pytest.mark.parametrize("said", ["high", "high\u2026"])
def test_a_level_the_window_ends_behind_is_read(said: str) -> None:
    assert typist.level_shown([said], "max") == "high"


async def test_a_capped_level_is_the_one_the_session_shows(harness: Harness) -> None:
    terminal = BoxTerminal()
    terminal.capped = "high"
    await working(harness, terminal)

    assert (await change(harness, effort="max"))["effort"] == "high"


async def test_the_rows_of_the_turn_do_not_bring_the_old_level_back(harness: Harness) -> None:
    """That turn goes on at the level it began with, and says so in every row."""
    entry = await working(harness, BoxTerminal())
    await change(harness, effort="max")

    async def row(level: str) -> Any:
        fields = transcripts.read_settings({"type": "assistant", "effort": level})
        await entry.channel.set_meta(**harness.hub.shared.settings_seen(entry, fields))
        return entry.session.effort

    assert await row("medium") == "max"
    # The next turn runs at the new level; a change made in the terminal counts again.
    assert await row("max") == "max"
    assert await row("low") == "low"


async def test_the_end_of_the_turn_lets_the_new_level_go(harness: Harness) -> None:
    entry = await working(harness, BoxTerminal())
    await change(harness, effort="max")

    await harness.hub.shared.tick(entry, running=False)

    seen = harness.hub.shared.settings_seen(entry, {"effort": "low"})
    assert seen == {"effort": "low"}


async def test_a_bridge_that_registers_again_keeps_the_new_level(harness: Harness) -> None:
    entry = await working(harness, BoxTerminal())
    await change(harness, effort="max")

    await harness.hub.attach_registered(FakeAttachment())

    assert entry.shared.effort_ahead == "max"


async def test_an_idle_terminal_is_confirmed_by_its_transcript(harness: Harness) -> None:
    terminal = BoxTerminal(in_turn=False)
    entry = await harness.attach(terminal)
    asked = asyncio.create_task(change(harness, effort="high"))
    await _until(lambda: terminal.applied_effort is not None)
    await harness.confirm(entry, "/effort", "Set effort level to high (this session only): more")

    assert (await asyncio.wait_for(asked, timeout=2))["effort"] == "high"


async def test_a_turn_the_device_has_not_heard_of_is_confirmed_by_the_screen(
    harness: Harness,
) -> None:
    await harness.attach(BoxTerminal())

    assert (await change(harness, effort="low"))["effort"] == "low"


# ------------------------------------------------------- what is in the way


@pytest.mark.parametrize("in_turn", [True, False])
@pytest.mark.parametrize("draft", ["half a draft ", "one\n  two ", "/", "/effort"])
async def test_words_in_the_prompt_box_are_never_sent(
    harness: Harness, draft: str, in_turn: bool
) -> None:
    """Whatever the count of keys says of them, and whatever the conversation looks like."""
    terminal = BoxTerminal(box=draft, in_turn=in_turn, draft=0)
    terminal.conversation = f"{OFFER}\n{MARK} /effort\n⏺ working on it"
    entry = await harness.attach(terminal)
    await harness.hub.shared.tick(entry, running=in_turn)

    assert await refusal(harness, effort="max") == ("conflict", typist.UNSENT)

    assert (terminal.box, terminal.sent) == (draft, [])
    assert terminal.applied_effort is None
    assert typist.ESCAPE not in terminal.typed
    assert entry.shared is not None and entry.shared.typed is None


async def test_a_stale_count_of_keys_does_not_keep_the_settings_shut(harness: Harness) -> None:
    """A draft taken back some way the proxy cannot count leaves a number and an empty box."""
    await working(harness, BoxTerminal(draft=6))

    assert (await change(harness, effort="low"))["effort"] == "low"


async def test_somebody_at_the_keyboard_is_left_alone(harness: Harness) -> None:
    terminal = BoxTerminal(idle_for=0.5)
    await working(harness, terminal)

    assert await refusal(harness, effort="max") == ("conflict", typist.BUSY)
    assert terminal.typed == []


async def test_a_question_is_answered_first(harness: Harness) -> None:
    terminal = BoxTerminal(dialog=True)
    entry = await working(harness, terminal)
    entry.shared.approvals["p-1"] = object()

    assert await refusal(harness, effort="max") == ("conflict", typist.ANSWER_FIRST)
    assert terminal.typed == []


async def test_a_question_the_device_has_not_heard_of_gets_no_enter(harness: Harness) -> None:
    """A question takes the place of the prompt box, so there is no box to read."""
    terminal = BoxTerminal(dialog=True)
    await working(harness, terminal)

    assert await refusal(harness, effort="max") == ("conflict", typist.BUSY)
    assert terminal.typed == ["/effort", typist.REDRAW, typist.BACKSPACE * len("/effort")]


async def test_a_slider_that_never_opens_does_not_stop_the_turn(harness: Harness) -> None:
    """Escape closes a dialog of the device's own, and nothing else, while a turn runs."""
    terminal = BoxTerminal(opens=False)
    await working(harness, terminal)

    code, _ = await refusal(harness, effort="max")

    assert code == "conflict"
    assert typist.ESCAPE not in terminal.typed


async def test_a_turn_being_stopped_is_left_to_end(harness: Harness) -> None:
    terminal = BoxTerminal()
    entry = await working(harness, terminal)
    entry.shared.stopping = True

    assert await refusal(harness, effort="max") == ("conflict", typist.BUSY)
    assert terminal.typed == []


async def test_an_older_claude_code_waits_for_its_turn_to_end(harness: Harness) -> None:
    harness.attachment.claude_version = "2.1.338"
    terminal = BoxTerminal()
    await working(harness, terminal)

    assert await refusal(harness, effort="max") == ("conflict", typist.BUSY)
    assert terminal.typed == []
    assert [takes_settings_in_turn(v) for v in ("2.1.339", "2.2.0", "2.1.338", "", None)] == [
        True,
        True,
        False,
        False,
        False,
    ]


# ------------------------------------------------------------ reading it


def test_the_prompt_box_is_the_last_one_drawn() -> None:
    assert typist.prompt_box(screen("/effort")) == "/effort"
    assert typist.prompt_box(screen("")) == ""
    assert typist.prompt_box(screen("one\n  two /effort")) == "one\n  two /effort"
    assert typist.prompt_box(screen("a draft") + screen("/effort")) == "/effort"
    # What the turn writes after the redraw stands behind the box.
    assert typist.prompt_box(screen("/effort") + "line 9 of the answer\n") == "/effort"


def test_where_there_is_no_prompt_box_none_is_read() -> None:
    assert typist.prompt_box("") is None
    assert typist.prompt_box("/effort") is None
    # A question in its place, and a message in the conversation, which has a plain space.
    assert typist.prompt_box(f"{RULE}\n Do you want to proceed?\n {MARK} 1. Yes\n") is None
    assert typist.prompt_box(f"{RULE}\n{MARK} /effort\n{RULE}\n") is None


def test_a_sentence_is_read_with_letters_missing_and_none_added() -> None:
    told = "Set m del to Opus 5.6 for this  ession only\n"
    assert redraw.between(told, *typist.MODEL_SHOWN) == ["opus5.6"]
    for head in ("Se  m d l to", "Set       to", "Set model   "):
        told = f"{head} Sonnet 5.6 for this session only\n"
        assert redraw.between(told, *typist.MODEL_SHOWN) == ["sonnet5.6"]
    for other in ("Settle it: Sonnet 5.6 for this session only", "Set model to Sonnet, as asked"):
        assert redraw.between(f"{other}\n", *typist.MODEL_SHOWN) == []
    said = "Set effort level to max (this session only): thinks for longer\n"
    assert redraw.between(said, *typist.EFFORT_SHOWN) == ["max"]
    footer = "←/→ to adjust · Enter to confirm · s for this session only · Esc to cancel\n"
    talk = "I will set effort level to low (this session only) for you\n"
    assert redraw.between(footer + talk, *typist.EFFORT_SHOWN) == []


@pytest.mark.parametrize(
    ("told", "name"),
    [
        ("Opus 5.6 (default) for this sessio…", "opus5.6(default)"),
        ("Opus 5.6 (default) f…", "opus5.6(default)"),
        ("Opus 5.6 (default)…", "opus5.6(default)…"),
        ("Opus 5…", "opus5…"),
    ],
)
def test_a_sentence_too_long_for_the_window_is_read(told: str, name: str) -> None:
    said = redraw.between(f"Set model to {told}\n", *typist.MODEL_SHOWN)
    assert said == [name]
    assert redraw.between(f"Kept model as {told}\n", *typist.MODEL_SHOWN) == []
