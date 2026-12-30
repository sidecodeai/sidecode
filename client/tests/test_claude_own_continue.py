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
from rc_client.sessions import resume as resume_module
from rc_client.sessions import shared as shared_module
from rc_client.sessions.attach import TurnHook
from rc_client.sessions.resume import (
    ALREADY_RUNNING,
    CONTINUES_ITSELF,
    OUT_OF_ATTEMPTS,
    RESUME_PROMPT,
    ResumeScheduler,
)
from tests.limit_helpers import quick
from tests.test_claude_subagents import MirrorHarness, assistant, user_row, write_agent
from tests.test_claude_subagents import mirrored as mirrored

Rows = list[dict[str, Any]]
RECORDED: dict[str, Rows] = json.loads(
    (Path(__file__).parent / "fixtures/claude/limit-rows-2.1.358.json").read_text(encoding="utf-8")
)["rows"]
MINUTE = 60 * 1000
SET = "Usage limit reached · set to continue automatically at 10:20pm"
CANCELLED = "Automatic continue cancelled · /rate-limit-options to wait again"
TURNED_OFF = "Automatic continue was turned off · this task will not resume on its own"
STOPPED = (
    "Automatic continue stopped after repeated usage limit hits · This task will not "
    "resume on its own (/rate-limit-options to try again)"
)
FAR_OUT = (
    "Automatic continue stopped · the usage limit now resets more than 24 hours out, so this "
    "task will not resume on its own (/rate-limit-options to wait anyway)"
)
DID_NOT_RUN = (
    "Automatic continue did not run · the continuation was blocked before it reached the model, "
    "so this task did not resume on its own · send a prompt to continue"
)
RELAUNCHED = (
    "Automatic continue cancelled · Claude Code relaunched during the wait, so the task "
    "will not resume on its own when the usage limit resets"
)
GAVE_UP = [STOPPED, FAR_OUT, DID_NOT_RUN, RELAUNCHED]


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
        (CANCELLED, OwnContinue.CALLED_OFF),
        (
            "<local-command-stdout>\x1b[2mAutomatic continue cancelled. Your session will wait for "
            "you instead; /rate-limit-options can arm it again.\x1b[22m</local-command-stdout>",
            OwnContinue.CALLED_OFF,
        ),
        (STOPPED, OwnContinue.GAVE_UP),
        # The rest are from the program's own text.
        (FAR_OUT, OwnContinue.GAVE_UP),
        (
            "Automatic continue stopped · your login changed or ended · send a prompt to continue",
            OwnContinue.GAVE_UP,
        ),
        (DID_NOT_RUN, OwnContinue.GAVE_UP),
        (RELAUNCHED, OwnContinue.GAVE_UP),
        (TURNED_OFF, OwnContinue.CALLED_OFF),
        ("Automatic continue at the usage-limit reset was cancelled.", OwnContinue.CALLED_OFF),
        (
            "The automatic continue at the usage-limit reset was cancelled "
            "(/rate-limit-options to wait again).",
            OwnContinue.CALLED_OFF,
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
    await session.reads([typed])
    assert session.resumes() == ["scheduled"]
    await session.reads([reply])

    assert session.harness.events("user_message")[-1]["text"] == text
    assert session.notices() == []
    assert session.harness.events("resume")[-1]["reason"] == ALREADY_RUNNING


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


def ours(text: str, message_id: str) -> dict[str, Any]:
    """The row of a message the device hands over, a resume or an app's."""
    said = f'<channel source="rc" message_id="{message_id}">\n{text}\n</channel>'
    origin = {"kind": "channel", "server": "rc"}
    return user_row(said, message_id, isMeta=True, origin=origin)


async def meets_it_again(session: Session, number: int, together: bool) -> None:
    """A turn stops at the limit, Claude Code goes on three times by itself, and gives up."""
    rows = RECORDED["three times"]
    stop, own = rows[1], rows[6]
    met = [{**stop, "uuid": f"stop-{number}"}]
    word = [{**line(SET), "uuid": f"set-{number}"}]
    await session.reads(*([met + word] if together else [met, word]))
    for again in range(3):
        await session.reads([{**own, "uuid": f"own-{number}-{again}"}])
        last = [{**line(STOPPED), "uuid": f"stopped-{number}"}] if again == 2 else []
        await session.reads([*last, {**stop, "uuid": f"stop-{number}-{again}"}])


@pytest.mark.parametrize("together", [True, False], ids=["in one read", "in two reads"])
async def test_the_two_of_them_do_not_take_turns_for_ever(opened: Opened, together: bool) -> None:
    """7.2: the third resumed turn that meets the limit is the last, whoever went on between."""
    rows = RECORDED["three times"]
    session = await opened(rows)
    await session.reads(rows[:1])
    for number in range(6):
        before = len(session.sent)
        await meets_it_again(session, number, together)
        await session.after_the_reset(rows)
        if len(session.sent) == before:
            break
        await session.reads([ours(RESUME_PROMPT, f"resume-{number}")])

    assert session.sent == [RESUME_PROMPT] * 3
    assert session.pending is None
    last = session.harness.events("resume")[-1]
    assert (last["status"], last["reason"]) == ("dropped", OUT_OF_ATTEMPTS)
    assert session.resumes().count("dropped") == 1

    # What the person begins from an app then is counted anew.
    await session.harness.hub.resumes.cancelled_by_person("sess-1")
    await session.reads([ours("Go on", "u9")])
    await meets_it_again(session, 9, together)
    assert await session.after_the_reset(rows) == [RESUME_PROMPT] * 4


@pytest.mark.parametrize(
    ("word", "steps"), [(None, ["scheduled"]), (SET, []), (STOPPED, ["scheduled"])]
)
async def test_subagents_that_work_on_after_the_stop_end_the_turn_once(
    opened: Opened, monkeypatch: pytest.MonkeyPatch, word: str | None, steps: list[str]
) -> None:
    """The stop is the turn's, which is open until the last of them has ended."""
    rows = RECORDED["escape"]
    session = await opened(rows)
    harness = session.harness
    await harness.hub.attach_turn(TurnHook("sess-1", "prompt", prompt_kind="person"))
    await harness.hub.attach_turn(TurnHook("sess-1", "agent_start", agent_id="agent-1"))
    harness.subagent("agent-1", [assistant("tool_use")])
    monkeypatch.setattr(shared_module, "PROMPT_GUARD", 0.0)
    await session.reads(rows[:1], [rows[1], *([line(word)] if word else [])])
    assert (harness.events("turn_completed"), session.resumes()) == ([], [])

    write_agent(harness.subagents, "agent-1", [assistant("end_turn")])
    await harness.hub.attach_turn(TurnHook("sess-1", "agent_stop", agent_id="agent-1"))
    await session.reads([], [])
    [ended] = harness.events("turn_completed")
    assert "limit" in ended
    assert session.resumes() == steps


# ------------------------------------------------------------- called off


def line(text: str) -> dict[str, Any]:
    """A row the CLI writes in its own name, as recorded, with other words."""
    return {**RECORDED["escape"][2], "uuid": text[:40], "content": text}


@pytest.mark.parametrize("words", [CANCELLED, TURNED_OFF], ids=["cancelled", "turned off"])
@pytest.mark.parametrize("late", [False, True], ids=["before the reset", "after the reset"])
@pytest.mark.parametrize(
    ("reads", "steps"),
    [([1, 4], []), ([1, 3, 4], []), ([1, 2, 3, 4], ["scheduled", "cancelled"])],
    ids=["with the stop", "after both", "one by one"],
)
async def test_what_the_person_called_off_stays_off(
    opened: Opened, words: str, late: bool, reads: list[int], steps: list[str]
) -> None:
    """Or may have: "turned off" does not tell who did."""
    rows = [*RECORDED["escape"][:3], line(words)]
    session = await opened(rows)
    for begin, end in zip([0, *reads], reads, strict=False):
        if late and end == len(rows):
            session.clock.now = reset_of(rows) + 1
        await session.reads(rows[begin:end])
    assert (session.pending, session.resumes()) == (None, steps)
    assert session.notices() == [SET, words]
    assert await session.after_the_reset(rows) == []


@pytest.mark.parametrize("version", ["2.1.358", None])
async def test_a_resume_that_was_scheduled_goes_with_it(
    opened: Opened, version: str | None
) -> None:
    rows = RECORDED["escape"]
    session = await opened(rows, version=version)
    await session.reads(rows[:1], rows[1:2])
    assert session.pending is not None
    await session.reads(rows[3:])
    assert (session.pending, session.resumes()) == (None, ["scheduled", "cancelled"])
    assert await session.after_the_reset(rows) == []


async def test_it_is_called_off_for_that_stop_alone(opened: Opened) -> None:
    rows = RECORDED["escape"]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:])
    assert session.resumes() == []
    await session.reads([user_row("go on", "u9")], [{**rows[1], "uuid": "later"}])
    assert session.resumes() == ["scheduled"]


@pytest.mark.parametrize("called_off", [True, False], ids=["called off", "a resume to come"])
async def test_a_prompt_that_was_blocked_is_no_second_stop(
    opened: Opened, monkeypatch: pytest.MonkeyPatch, called_off: bool
) -> None:
    """A hook of the person's own can keep a prompt from the model, which then leaves no row."""
    rows = RECORDED["escape"] if called_off else RECORDED["escape"][:2]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:])
    steps = session.resumes()
    entry = session.harness.hub.entry("sess-1")
    await session.harness.hub.attach_turn(TurnHook("sess-1", "prompt", prompt_kind="person"))
    assert entry.session.turn is not None

    monkeypatch.setattr(shared_module, "PROMPT_GUARD", 0.0)
    await session.reads([line("Something else")])
    assert entry.session.turn is None
    first, second = session.harness.events("turn_completed")
    assert "limit" in first and "limit" not in second
    assert session.resumes() == steps
    assert await session.after_the_reset(rows) == ([] if called_off else [RESUME_PROMPT])


async def test_in_its_menu_it_is_asked_to_go_on_and_called_off_once_more(opened: Opened) -> None:
    rows = RECORDED["wait here"]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:2], rows[2:4], rows[4:7])
    assert session.resumes() == ["scheduled", "cancelled"]
    assert session.harness.events("resume")[-1]["reason"] == CONTINUES_ITSELF
    await session.reads(rows[7:])
    assert (session.pending, session.resumes()) == (None, ["scheduled", "cancelled"])
    assert await session.after_the_reset(rows) == []


@pytest.mark.parametrize("together", [True, False], ids=["with the stop", "after it"])
async def test_a_claude_code_that_ended_or_moved_gets_no_resume(
    opened: Opened, together: bool
) -> None:
    rows = RECORDED["exit"]
    session = await opened(rows)
    await session.reads(rows[:1], *([rows[1:]] if together else [rows[1:3], rows[3:]]))
    assert (session.pending, session.resumes()) == (None, [])
    assert len(session.notices()) == 2


# ------------------------------------------------- given up by Claude Code itself


@pytest.mark.parametrize("words", GAVE_UP)
@pytest.mark.parametrize("together", [True, False], ids=["with the stop", "after it"])
async def test_where_it_gives_up_the_resume_is_the_device_s_again(
    opened: Opened, words: str, together: bool
) -> None:
    rows = [*RECORDED["escape"][:3], line(words)]
    session = await opened(rows)
    await session.reads(rows[:1], *([rows[1:]] if together else [rows[1:3], rows[3:]]))
    assert session.resumes() == ["scheduled"]
    assert session.pending == reset_of(rows) + MINUTE
    assert await session.after_the_reset(rows) == [RESUME_PROMPT]


@pytest.mark.parametrize("words", GAVE_UP)
async def test_where_the_limit_has_reset_it_goes_at_once(opened: Opened, words: str) -> None:
    rows = RECORDED["escape"][:3]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:])
    session.clock.now = now = reset_of(rows) + 90 * MINUTE
    await session.reads([line(words)])
    assert session.pending == now
    await session.harness.hub.resumes.tick()
    assert session.sent == [RESUME_PROMPT]


@pytest.mark.parametrize("ends", ["at the old stop", "well"])
async def test_a_continue_that_was_blocked_leaves_the_resume_to_the_device(
    opened: Opened, ends: str
) -> None:
    """The hook may have opened a turn for a prompt that then reached no model."""
    rows = RECORDED["escape"][:3]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:])
    session.clock.now = reset_of(rows) + MINUTE
    entry = session.harness.hub.entry("sess-1")
    await entry.channel.begin_turn("terminal")
    if ends == "well":
        await session.harness.hub.shared.own_continue(entry, OwnContinue.GAVE_UP)
        assert session.resumes() == []
        await entry.channel.end_turn("completed", 10)
    else:
        await session.reads([line(DID_NOT_RUN)])
    assert entry.session.turn is None
    assert session.resumes() == ["scheduled"]
    assert await session.after_the_reset(rows) == [RESUME_PROMPT]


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
    monkeypatch.setattr(resume_module, "find_transcript", lambda _id: session.harness.transcript)
    await session.harness.hub.shared.own_continue(entry, OwnContinue.GAVE_UP)
    assert session.pending == reset_of(rows) + MINUTE


TYPED = {"origin": {"kind": "human"}, "promptSource": "typed"}
ANSWERED: Rows = [user_row("go on", "u9", **TYPED), assistant("end_turn")]
STOPPED_BY_KEY: Rows = [
    user_row("go on", "u9", **TYPED),
    user_row("[Request interrupted by user]", "u10"),
]


@pytest.mark.parametrize("late", [False, True], ids=["before the reset", "after the reset"])
@pytest.mark.parametrize(
    ("since", "on"),
    [(ANSWERED, True), (STOPPED_BY_KEY, True), ([], False)],
    ids=["a turn ended well", "the person stopped a turn", "the account does not resume"],
)
async def test_where_it_gives_up_a_resume_has_its_usual_conditions(
    opened: Opened, since: Rows, on: bool, late: bool
) -> None:
    rows = RECORDED["escape"][:3]
    session = await opened(rows, on=on)
    await session.reads(rows[:1], rows[1:], *([row] for row in since))
    if late:
        session.clock.now = reset_of(rows) + 1
    await session.reads([line(FAR_OUT)])
    assert (session.pending, session.resumes()) == (None, [])
    assert await session.after_the_reset(rows) == []


# --------------------------------------------------- a turn that ended well after it


FROM_A_TASK: Rows = [
    user_row("<task-notification>\n<summary>done</summary>\n</task-notification>", "u9"),
    assistant("end_turn"),
]


@pytest.mark.parametrize("since", [ANSWERED, FROM_A_TASK], ids=["the person's", "a task's"])
async def test_a_turn_that_ended_well_clears_the_resume(opened: Opened, since: Rows) -> None:
    rows = RECORDED["escape"][:2]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:], *([row] for row in since))
    assert session.harness.events("turn_completed")[-1]["stop_reason"] == "completed"
    assert (session.pending, session.resumes()) == (None, ["scheduled", "cancelled"])
    assert session.harness.events("resume")[-1]["reason"] == ALREADY_RUNNING
    assert await session.after_the_reset(rows) == []


LOOKED_AT_USAGE: Rows = [
    user_row(
        "<command-name>/usage</command-name>\n<command-message>usage</command-message>\n"
        "<command-args></command-args>",
        "u9",
    ),
    user_row("<local-command-stdout>Settings dialog dismissed</local-command-stdout>", "u10"),
]
FAILED: Rows = [
    user_row("<task-notification>\n<summary>done</summary>\n</task-notification>", "u9"),
    assistant("stop_sequence", isApiErrorMessage=True, apiErrorStatus=500, error="server_error"),
]


@pytest.mark.parametrize("since", [LOOKED_AT_USAGE, FAILED], ids=["a look at the usage", "failed"])
async def test_what_does_not_go_on_from_the_stop_leaves_the_resume(
    opened: Opened, since: Rows
) -> None:
    rows = RECORDED["escape"][:2]
    session = await opened(rows)
    await session.reads(rows[:1], rows[1:], *([row] for row in since))
    # The last of the subagents' work: a turn for the apps, and none for the CLI.
    channel = session.harness.hub.entry("sess-1").channel
    await channel.begin_turn("terminal")
    await channel.end_turn("completed", 10)
    assert session.resumes() == ["scheduled"]
    assert await session.after_the_reset(rows) == [RESUME_PROMPT]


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
    assert entry.shared is not before, "the same process, dialled again"
    assert entry.shared.own_word is OwnContinue.GOES_ON

    other = type(before.attachment)(session_id="sess-1", cwd=session.harness.cwd)
    other.pid, other.claude_version = 999, "2.1.358"
    await hub.attach_registered(other)
    assert entry.shared.own_word is None
