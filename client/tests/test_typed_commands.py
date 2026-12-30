"""Amendment A80: a command an app sends to a session somebody's terminal has.

The device types the line, looks at the prompt box and presses Enter only when it holds that line
and nothing else.
"""

from __future__ import annotations

import unicodedata
from typing import Any

import pytest

from rc_client.agents.claude import initialize
from rc_client.errors import RcError
from rc_client.sessions import typist
from rc_client.sessions.attach import TurnHook
from tests.test_claude_command_lists import answered
from tests.test_typist import FakeTerminal, Harness
from tests.test_typist_in_turn import RULE, BoxTerminal, screen

REQUEST = "5c1d7e2a-9b3f-4a8c-8d6e-0f1a2b3c4d5e"
TIDY = {"name": "tidy", "description": "Tidy a file", "argumentHint": "[file]", "source": "user"}
COMPACT = {"name": "compact", "description": "Free up context", "builtin": True}
FAMILY = "\U0001f468\u200d\U0001f469\u200d\U0001f467"


@pytest.fixture
async def harness(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    async def asked(*argv: str, **how: Any) -> Any:
        return answered(TIDY, COMPACT)

    monkeypatch.setattr(initialize, "run_helper", asked)
    monkeypatch.setattr(typist, "REDRAW_TIMEOUT", 0.3)
    built = Harness(tmp_path)
    built.attachment.claude_version = "2.1.358"
    yield built
    built.close()


async def run(harness: Harness, name: str, argument: str | None = None) -> None:
    asked = {"session_id": "sess-1", "name": name, "id": REQUEST}
    assert await harness.hub.command({**asked, "argument": argument}) == {}


async def refusal(harness: Harness, name: str, argument: str | None = None) -> tuple[str, str]:
    with pytest.raises(RcError) as caught:
        await run(harness, name, argument)
    return caught.value.code, caught.value.message


async def test_a_skill_is_typed_with_its_words_and_shown_once(harness: Harness) -> None:
    terminal = BoxTerminal(in_turn=False)
    entry = await harness.attach(terminal)

    await run(harness, "tidy", "notes.md 请整理")

    line = "/tidy notes.md 请整理"
    assert terminal.typed == [line, typist.REDRAW, typist.ENTER]
    assert terminal.sent == [line]
    [echo] = harness.events("user_message")
    assert (echo["block_id"], echo["text"], echo["source"]) == (REQUEST, line, "remote")
    # The row the CLI writes for it is that bubble's, and the same one again is the person's.
    assert await harness.hub.shared.typed_command(entry, line) is True
    assert await harness.hub.shared.typed_command(entry, line) is False


async def test_a_long_line_is_known_though_the_box_breaks_it(harness: Harness) -> None:
    class Wrapping(BoxTerminal):
        def _press(self, data: str) -> None:
            whole = self.box
            if data == typist.REDRAW:
                shown = unicodedata.normalize("NFC", whole)
                self.box = "\n  ".join(shown[at : at + 30] for at in range(0, len(shown), 30))
            super()._press(data)
            if data == typist.REDRAW:
                self.box = whole

    terminal = Wrapping(in_turn=False)
    await harness.attach(terminal)
    # The box shows the accent and its letter as one character.
    words = "整理一下这个文件。" * 20 + "and nothing else, cafe\u0301"

    await run(harness, "tidy", words)

    assert terminal.sent == [f"/tidy {words}"]


async def test_a_line_the_box_shows_only_the_end_of_is_taken_back(harness: Harness) -> None:
    """Seen on 2.1.358: 890 Chinese characters in a window of 40 rows."""

    class Low(BoxTerminal):
        def _press(self, data: str) -> None:
            super()._press(data)
            if data == typist.REDRAW:
                self.drawn = screen(None, f"{RULE}\n{self.box[-300:]}\n{RULE}")

    terminal = Low(in_turn=False)
    await harness.attach(terminal)

    assert await refusal(harness, "tidy", "请" * 890) == ("bad_request", typist.TOO_TALL)

    assert (terminal.box, terminal.sent) == ("", [])


async def test_the_turn_it_begins_is_the_apps(harness: Harness) -> None:
    entry = await harness.attach(BoxTerminal(in_turn=False))
    await run(harness, "tidy")
    await harness.hub.shared.typed_command(entry, "/tidy")
    # What a skill expands to is a hidden row, which the transcript's reader takes for the person's.
    await harness.hub.shared.tick(entry, running=True, trigger="terminal")
    await harness.hub.shared.tick(entry, running=False)
    await harness.hub.shared.tick(entry, running=True, trigger="terminal")

    assert [event["trigger"] for event in harness.events("turn_started")] == ["remote", "terminal"]


async def test_a_prompt_the_person_types_next_is_theirs(harness: Harness) -> None:
    entry = await harness.attach(BoxTerminal(in_turn=False))
    await run(harness, "compact")
    await harness.hub.shared.typed_command(entry, "/compact")
    hook = TurnHook("sess-1", "prompt", prompt_kind="person")
    await harness.hub.shared.turn_hook(entry, hook)

    assert [event["trigger"] for event in harness.events("turn_started")] == ["terminal"]


async def test_compact_is_one_bubble_however_long_it_takes(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude Code 2.1.358 writes the command's row when the conversation has been summarised."""
    entry = await harness.attach(BoxTerminal(in_turn=False))
    monkeypatch.setattr(typist, "ECHO_WINDOW", 0.0)

    await run(harness, "compact", "keep the names")

    state = entry.shared
    assert state is not None and state.typed is not None and state.typed.expired
    assert state.injectable
    assert await harness.hub.shared.typed_command(entry, "/compact keep the names") is True


# ------------------------------------------------------------- what is refused


@pytest.mark.parametrize(
    "words",
    [
        "one\ntwo",
        "a\tb",
        "one\u2028two",
        "x" * 895,
        "ends in \\",
        "see @notes",
        "@",
        "fix :sm",
    ],
)
async def test_a_line_enter_would_not_send_as_it_is_is_not_typed(
    harness: Harness, words: str
) -> None:
    terminal = BoxTerminal(in_turn=False)
    entry = await harness.attach(terminal)

    assert (await refusal(harness, "tidy", words))[0] == "bad_request"

    assert terminal.typed == []
    assert entry.shared is not None and entry.shared.typed is None
    assert harness.events("user_message") == []


@pytest.mark.parametrize(
    "words", ["$HOME `x` 100%", "a@b.org", "@notes first", "at 10:30", "10 :", "x" * 894, FAMILY]
)
async def test_a_line_that_only_looks_like_one_is(harness: Harness, words: str) -> None:
    terminal = BoxTerminal(in_turn=False)
    await harness.attach(terminal)
    await run(harness, "tidy", words)
    assert terminal.sent == [f"/tidy {words}"]


async def test_words_in_the_box_are_left_as_they_were(harness: Harness) -> None:
    terminal = BoxTerminal(box="half a draft ", in_turn=False, draft=0)
    entry = await harness.attach(terminal)

    assert await refusal(harness, "tidy", "notes.md") == ("conflict", typist.UNSENT)

    assert (terminal.box, terminal.sent) == ("half a draft ", [])
    assert harness.events("user_message") == []
    state = entry.shared
    assert state is not None and (state.typed, state.echo, state.asked) == (None, None, False)


class Interrupted(BoxTerminal):
    """The person uses the terminal while the device looks at the prompt box."""

    def __init__(self, words: str, **known: Any) -> None:
        super().__init__(in_turn=False, draft=0, **known)
        self.words = words

    def _press(self, data: str) -> None:
        super()._press(data)
        if data.startswith("/tidy"):
            self.box += self.words
            self.idle_for = 0.0


async def test_words_typed_behind_a_command_are_neither_sent_nor_deleted(harness: Harness) -> None:
    terminal = Interrupted("wait")
    entry = await harness.attach(terminal)

    assert await refusal(harness, "tidy", "notes.md") == ("conflict", typist.UNSENT)

    assert (terminal.box, terminal.sent) == ("/tidy notes.mdwait", [])
    assert entry.shared is not None and entry.shared.typed is None


async def test_a_command_behind_the_person_s_words_is_taken_back(harness: Harness) -> None:
    """They only moved the mouse, which the terminal tells as it tells a key."""
    terminal = Interrupted("", box="half a draft ")
    await harness.attach(terminal)

    assert await refusal(harness, "tidy", "notes.md") == ("conflict", typist.UNSENT)

    assert (terminal.box, terminal.sent) == ("half a draft ", [])


def test_taking_a_line_back_never_takes_a_letter_more() -> None:
    assert typist.presses("/tidy 请 x") == 9
    assert typist.presses(f"/x {FAMILY}!") == 5
    assert typist.presses("/x e\u0301 \u2764\ufe0f \U0001f44d\U0001f3fd") == 8
    assert typist.presses("/x \U0001f1e8\U0001f1ed\U0001f1eb\U0001f1f7") == 5
    assert typist.presses("/x \u1112\u1161\u11ab") == 4


@pytest.mark.parametrize(
    ("words", "count"),
    [
        ("\u0e19\u0e49\u0e33", 1),  # Thai: a tone mark and the vowel am
        ("\u0ea5\u0eb3", 1),  # Lao: the same vowel
        ("\u0915\u094d\u0937\u093f", 1),  # Hindi: two consonants tied by a virama, and a vowel
        ("\u0915\u094d\u200d\u0937", 1),  # the same with a joiner behind the virama
        ("\uff76\uff9e\uff8a\uff9f", 2),  # half-width katakana with their voiced marks
        ("\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f", 1),  # England
        ("\u1100\uac00\ud7cb", 1),  # old Hangul
        ("[Image #1]", 1),
        ("[Pasted text #12 +3 lines] now", 5),
        ("[Image one]", 11),
    ],
)
def test_what_one_backspace_takes_is_counted_once(words: str, count: int) -> None:
    assert typist.presses(words) == count


async def test_a_turn_a_name_nobody_offers_and_a_person_typing_are_refused(
    harness: Harness,
) -> None:
    terminal = BoxTerminal(in_turn=False)
    entry = await harness.attach(terminal)
    assert (await refusal(harness, "dance"))[0] == "not_found"
    terminal.idle_for = 0.5
    assert await refusal(harness, "tidy") == ("conflict", typist.BUSY)
    terminal.idle_for = 5.0
    await harness.hub.shared.tick(entry, running=True)
    assert (await refusal(harness, "tidy"))[0] == "conflict"
    assert terminal.typed == []


async def test_a_cli_whose_box_cannot_be_checked_only_compacts(harness: Harness) -> None:
    harness.attachment.claude_version = "2.1.338"
    terminal = FakeTerminal()
    await harness.attach(terminal)

    # An app can still have the list of the CLI that ran here before.
    assert await refusal(harness, "tidy") == ("unsupported", typist.TOO_OLD)
    assert (await refusal(harness, "dance"))[0] == "not_found"
    assert terminal.typed == []

    await run(harness, "compact")
    assert terminal.typed == ["/compact\r"]


@pytest.mark.parametrize(
    ("version", "offered"),
    [("2.1.358", ["tidy", "compact"]), ("2.1.338", ["compact"]), (None, ["compact"])],
)
async def test_a_terminal_is_offered_what_can_be_typed_into_it(
    harness: Harness, version: str | None, offered: list[str]
) -> None:
    harness.attachment.claude_version = version
    await harness.attach(BoxTerminal(in_turn=False))

    listed = (await harness.hub.commands({"session_id": "sess-1"}))["commands"]

    # The device's own two need no terminal (A82).
    assert {command["name"] for command in listed} == {*offered, "status", "skills"}
