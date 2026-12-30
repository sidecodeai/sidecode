"""A63: Claude Code going on by itself after a usage limit, and the resume of the device beside it.

The rows are recorded (`fixtures/claude/limit-rows-2.1.358.json`), and are given to an attached
session as its transcript grows: one of the two may continue it, and never both.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude.own_continue import OwnContinue, told
from rc_client.agents.claude.transcripts import TranscriptTailer
from rc_client.sessions import shared as shared_module
from rc_client.sessions.resume import CONTINUES_ITSELF, RESUME_PROMPT, ResumeScheduler
from tests.limit_helpers import quick
from tests.test_claude_subagents import MirrorHarness, assistant, user_row
from tests.test_claude_subagents import mirrored as mirrored

Rows = list[dict[str, Any]]
RECORDED: dict[str, Rows] = json.loads(
    (Path(__file__).parent / "fixtures/claude/limit-rows-2.1.358.json").read_text(encoding="utf-8")
)["rows"]
MINUTE = 60 * 1000
SET = "Usage limit reached · set to continue automatically at 10:20pm"
CANCELLED = "Automatic continue cancelled · /rate-limit-options to wait again"


def reset_of(rows: Rows) -> int:
    """When the limit of the last stop among these rows resets, in milliseconds."""
    return int([row["quotaLimits"]["resetsAt"] for row in rows if "quotaLimits" in row][-1]) * 1000


class Clock:
    def __init__(self, now: int) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now


class Session:
    """An attached session whose account resumes after a limit, and what the apps are told."""

    def __init__(self, harness: MirrorHarness, clock: Clock) -> None:
        self.harness, self.clock = harness, clock
        self.sent: list[str] = []

    async def reads(self, *passes: Rows) -> None:
        for rows in passes:
            self.harness.write(rows)
            await self.harness.mirror.tail_once()

    def resumes(self) -> list[str]:
        return [str(event["status"]) for event in self.harness.events("resume")]

    def notices(self) -> list[str]:
        return [str(event["text"]) for event in self.harness.events("notice")]

    @property
    def pending(self) -> int | None:
        resume = self.harness.hub.entry("sess-1").session.resume
        return resume.at if resume is not None else None

    async def after_the_reset(self, rows: Rows) -> list[str]:
        """What the device sends once the time of a resume has passed."""
        self.clock.now = reset_of(rows) + 2 * MINUTE
        await self.harness.hub.resumes.tick()
        return self.sent


Opened = Callable[..., Any]


@pytest.fixture
def opened(mirrored: MirrorHarness, monkeypatch: pytest.MonkeyPatch) -> Opened:
    async def open_at(rows: Rows, *, on: bool = True, version: str | None = "2.1.358") -> Session:
        quick(monkeypatch)
        clock = Clock(reset_of(rows[:3]) - 60 * MINUTE)
        mirrored.hub.resumes = ResumeScheduler(mirrored.hub, clock)
        await mirrored.hub.resumes.set_enabled(on)
        entry = await mirrored.attach()
        entry.shared.attachment.claude_version = version
        session = Session(mirrored, clock)

        async def send(params: dict[str, Any], source: str) -> dict[str, Any]:
            session.sent.append(params["text"])
            return {}

        monkeypatch.setattr(mirrored.hub, "send", send)
        return session

    return open_at


# ------------------------------------------------------------------ its words


@pytest.mark.parametrize(
    ("line", "word"),
    [
        (SET, OwnContinue.GOES_ON),
        ("Usage limit reached again · set to continue automatically at 1am", OwnContinue.GOES_ON),
        ("Usage limit reset · Continuing automatically", OwnContinue.GOES_ON),
        (
            "<local-command-stdout>Claude Code will continue automatically at 10:26pm. Keep this "
            "session open; it may still pause for permission prompts.</local-command-stdout>",
            OwnContinue.GOES_ON,
        ),
        (CANCELLED, OwnContinue.WAITS),
        (
            "<local-command-stdout>\x1b[2mAutomatic continue cancelled. Your session will wait for "
            "you instead; /rate-limit-options can arm it again.\x1b[22m</local-command-stdout>",
            OwnContinue.WAITS,
        ),
        (
            "Automatic continue stopped after repeated usage limit hits · This task will not "
            "resume on its own (/rate-limit-options to try again)",
            OwnContinue.WAITS,
        ),
        # The rest are from the program's own text.
        (
            "Automatic continue was turned off · this task will not resume on its own",
            OwnContinue.WAITS,
        ),
        (
            "The automatic continue at the usage-limit reset was cancelled "
            "(/rate-limit-options to wait again).",
            OwnContinue.WAITS,
        ),
        (
            "Automatic continue cancelled · Claude Code relaunched during the wait, so the task "
            "will not resume on its own when the usage limit resets",
            OwnContinue.WAITS,
        ),
        (
            "Automatic continue cancelled · Claude Code exited during the wait, so the task will "
            "not resume on its own when the usage limit resets",
            OwnContinue.LEFT,
        ),
        (
            "Automatic continue cancelled · this session moved to the background, so the task "
            "will not resume on its own when the usage limit resets",
            OwnContinue.LEFT,
        ),
        (
            "Automatic continue cancelled · sending this session to the cloud, so the task will "
            "not resume here on its own when the usage limit resets",
            OwnContinue.LEFT,
        ),
        ("Unknown command: /no-such-name", None),
        ("You've hit your 5-hour limit · resets 10:20pm (UTC)", None),
        ("<local-command-stdout>  tidy: Continue automatically</local-command-stdout>", None),
        ("", None),
    ],
)
def test_what_each_of_its_lines_says(line: str, word: OwnContinue | None) -> None:
    assert told(line) is word


def test_its_lines_are_shown_in_its_words_and_no_others_are() -> None:
    tailer = TranscriptTailer(path="/nonexistent", cwd="/repo")
    line = {"type": "system", "subtype": "informational", "level": "notice", "content": SET}
    other = {**line, "level": "warning", "content": "Unknown command: /no-such-name"}
    [word, shown] = [*tailer.translate(line), *tailer.translate(other)]
    assert word.fields == {"word": OwnContinue.GOES_ON}
    assert (shown.kind, shown.fields) == ("notice", {"level": "info", "text": SET})


@pytest.mark.parametrize(
    "text",
    [SET, CANCELLED, "<local-command-stdout>Claude Code will continue automatically at 1am"],
)
async def test_the_same_words_in_a_message_say_nothing(opened: Opened, text: str) -> None:
    rows = RECORDED["escape"][:2]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:])
    typed = {**user_row(text, "u8"), "origin": {"kind": "human"}, "promptSource": "typed"}
    reply = assistant("end_turn")
    reply["message"]["content"] = [{"type": "text", "text": text}]
    await session.reads([typed], [reply])

    assert session.harness.events("user_message")[-1]["text"] == text
    assert session.notices() == []
    assert session.resumes() == ["scheduled"]


# --------------------------------------------------------- one continue, not two


@pytest.mark.parametrize("together", [True, False], ids=["in one read", "in two reads"])
async def test_a_stop_it_goes_on_from_by_itself_gets_no_resume(
    opened: Opened, together: bool
) -> None:
    rows = RECORDED["goes on"]
    session = await opened(rows)
    await session.reads(rows[:1], *([rows[1:3]] if together else [rows[1:2], rows[2:3]]))

    assert session.pending is None
    assert session.resumes() == ([] if together else ["scheduled", "cancelled"])
    if not together:
        assert session.harness.events("resume")[-1]["reason"] == CONTINUES_ITSELF
    assert session.notices() == ["Usage limit reached · set to continue automatically at 7:21pm"]
    [ended] = session.harness.events("turn_completed")
    assert "limit" in ended
    assert await session.after_the_reset(rows[:3]) == []


async def test_the_line_may_come_before_the_stop(opened: Opened) -> None:
    rows = RECORDED["typed again"]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:3], rows[3:5], rows[5:])
    assert [row["type"] for row in rows[4:]] == ["system", "assistant"]
    assert (session.pending, session.resumes()) == (None, [])
    assert len(session.harness.events("turn_completed")) == 2
    assert await session.after_the_reset(rows) == []


async def test_the_turns_it_goes_on_with_stop_without_a_word_until_the_third(
    opened: Opened,
) -> None:
    rows = RECORDED["three times"]
    session = await opened(rows)
    turns = [index for index, row in enumerate(rows) if row["type"] == "user"]
    first, second, third, fourth = turns
    await session.reads(rows[: first + 1], rows[first + 1 : second + 1])
    await session.reads(rows[second + 1 : third + 1], rows[third + 1 : fourth + 1])
    assert (session.pending, session.resumes()) == (None, [])

    session.clock.now = reset_of(rows) - MINUTE
    await session.reads(rows[fourth + 1 :])
    assert session.notices()[-1].startswith("Automatic continue stopped after repeated")
    assert session.resumes() == ["scheduled"]
    assert session.pending == reset_of(rows) + MINUTE
    assert await session.after_the_reset(rows) == [RESUME_PROMPT]


async def test_a_turn_that_ends_well_is_the_end_of_it(opened: Opened) -> None:
    """A later stop is another one, and gets a resume unless it says so again."""
    rows = RECORDED["goes on"]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:7], rows[7:])
    assert session.harness.events("turn_completed")[-1]["stop_reason"] == "completed"
    assert session.resumes() == []

    later = {**rows[1], "uuid": "later"}
    await session.reads([user_row("go on", "u9")], [later])
    assert session.resumes() == ["scheduled"]


# ------------------------------------------------------------- called off


async def test_called_off_the_resume_is_the_device_s_again(opened: Opened) -> None:
    rows = RECORDED["escape"]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:3], rows[3:])
    assert session.resumes() == ["scheduled"]
    assert session.pending == reset_of(rows) + MINUTE
    assert session.notices() == [SET, CANCELLED]
    assert await session.after_the_reset(rows) == [RESUME_PROMPT]


async def test_in_its_menu_it_is_asked_to_go_on_and_called_off_once_more(opened: Opened) -> None:
    rows = RECORDED["wait here"]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:4], rows[4:7])
    assert session.pending is None
    assert session.harness.events("resume")[-1]["reason"] == CONTINUES_ITSELF
    await session.reads(rows[7:])
    assert session.resumes() == ["scheduled", "cancelled", "scheduled"]


async def test_a_device_that_restarted_during_the_wait_knows_the_stop(
    opened: Opened, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The transcript has it, and nothing else does."""
    rows = RECORDED["escape"]
    session = await opened(rows)
    session.harness.write(rows[:3])
    session.harness.registry.set_kv(
        session.harness.mirror._offset_key("sess-1"),
        str(session.harness.transcript.stat().st_size),
    )
    entry = session.harness.hub.entry("sess-1")
    entry.transcript = None
    monkeypatch.setattr(shared_module, "find_transcript", lambda _id: session.harness.transcript)
    await session.harness.hub.shared.own_continue(entry, OwnContinue.WAITS)
    assert session.pending == reset_of(rows) + MINUTE


@pytest.mark.parametrize(
    ("name", "late", "on"),
    [("exit", False, True), ("escape", True, True), ("escape", False, False)],
    ids=["Claude Code ended", "after the reset", "the account does not resume"],
)
async def test_called_off_no_resume_is_due(opened: Opened, name: str, late: bool, on: bool) -> None:
    rows = RECORDED[name]
    session = await opened(rows, on=on)
    await session.reads(rows[:1], rows[1:3])
    if late:
        session.clock.now = reset_of(rows) + 1
    await session.reads(rows[3:])
    assert (session.pending, session.resumes()) == (None, [])
    assert len(session.notices()) == 2


@pytest.mark.parametrize("version", ["2.1.233", None])
async def test_a_version_that_is_not_known_to_go_on_keeps_the_resume(
    opened: Opened, version: str | None
) -> None:
    rows = RECORDED["goes on"]
    session = await opened(rows, version=version)
    await session.reads(rows[:1], rows[1:3])
    assert session.resumes() == ["scheduled"]


async def test_a_claude_code_started_anew_says_it_for_itself(opened: Opened) -> None:
    """What the last one said dies with it: another may have the setting off."""
    rows = RECORDED["goes on"]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:3])
    hub = session.harness.hub
    entry = hub.entry("sess-1")
    before = entry.shared
    again = type(before.attachment)(session_id="sess-1", cwd=session.harness.cwd)
    again.claude_version = "2.1.358"
    await hub.attach_registered(again)
    assert entry.shared is not before and entry.shared.goes_on, "the same process, dialled again"

    other = type(before.attachment)(session_id="sess-1", cwd=session.harness.cwd)
    other.pid, other.claude_version = 999, "2.1.358"
    await hub.attach_registered(other)
    assert not entry.shared.goes_on
