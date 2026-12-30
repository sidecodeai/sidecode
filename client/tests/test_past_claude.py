"""A81: Claude Code's older sessions, out of the transcripts it leaves on disk."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from rc_client.agents import past_files
from rc_client.agents.claude import past
from rc_client.agents.past import PastQuery, PastSession
from tests.helpers import event_validator
from tests.past_helpers import JUNE, MINUTE, Device, assistant, iso, text, transcript, user


def only(query: PastQuery | None = None) -> list[PastSession]:
    return past.page(query or PastQuery(limit=50)).sessions


def test_a_session_as_its_transcript_describes_it() -> None:
    transcript(
        "s1",
        [
            {"type": "mode", "mode": "normal"},
            user("Fix the auth\ntest", JUNE),
            assistant(text("Sure."), JUNE + MINUTE),
            {"type": "ai-title", "aiTitle": "Fix the auth test on Windows"},
            user("And now?", JUNE + 2 * MINUTE, "u2", gitBranch="fix-auth"),
        ],
        at=JUNE + 3 * MINUTE,
    )
    assert only() == [
        PastSession(
            session_id="s1",
            cwd="/work/app",
            title="Fix the auth test on Windows",
            updated_at=JUNE + 3 * MINUTE,
            created_at=JUNE,
            branch="fix-auth",
        )
    ]


def test_the_title_is_the_person_s_then_claude_s_then_the_first_message() -> None:
    first = user("/clear"), user("Look at\n the logs", uuid="u2")
    claude_s = {"type": "ai-title", "aiTitle": "Log review"}
    persons = {"type": "custom-title", "customTitle": "Logs, again"}
    transcript("a", [*first], at=JUNE + 3)
    transcript("b", [*first, claude_s], at=JUNE + 2)
    transcript("c", [*first, persons, claude_s], at=JUNE + 1)
    assert [(row.title, row.named) for row in only()] == [
        ("Look at the logs", False),
        ("Log review", False),
        ("Logs, again", True),
    ]


def test_a_title_near_the_end_of_a_large_file_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(past, "HEAD_BYTES", 1500)
    monkeypatch.setattr(past, "TAIL_BYTES", 600)
    filler = [assistant(text("word " * 50), JUNE, f"m{n}") for n in range(20)]
    late = {"type": "ai-title", "aiTitle": "Said late"}
    transcript("s1", [user("Start"), *filler, late])
    assert [row.title for row in only()] == ["Said late"]


def test_what_nobody_wrote_in_and_what_a_subagent_wrote_are_left_out() -> None:
    transcript("empty", [{"type": "mode", "mode": "normal"}])
    transcript("cleared", [user("<command-name>/clear</command-name>")])
    transcript("side", [user("Search the tests", isSidechain=True)])
    transcript("agent-a1b2", [user("Search the tests")])
    transcript("real", [user("Hello")])
    assert [row.session_id for row in only()] == ["real"]


def test_a_session_that_is_only_a_command_with_an_answer_has_no_title() -> None:
    transcript("s1", [user("<command-name>/init</command-name>"), assistant(text("Done."), JUNE)])
    assert [(row.session_id, row.title) for row in only()] == [("s1", "")]


def test_a_first_message_sent_from_an_app_names_the_session() -> None:
    tag = '<channel source="rc" origin="app" message_id="r1">\nCheck the build\n</channel>'
    origin = {"kind": "channel", "server": "rc"}
    transcript("s1", [user(tag, origin=origin), assistant(text("It is green."), JUNE)])
    assert [row.title for row in only()] == ["Check the build"]


# --------------------------------------------------------------------- opened


def conversation() -> list[dict[str, Any]]:
    tag = '<channel source="rc" origin="app" message_id="r1">\nRun them\n</channel>'
    call = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest"}}
    result = {"type": "tool_result", "tool_use_id": "t1", "content": "3 passed"}
    cut_off = {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "sleep 9"}}
    model = {"type": "model", "identity": {"modelId": "claude-opus-5"}}
    return [
        user("Write the tests", JUNE),
        {"type": "attachment", "attachment": model, "timestamp": iso(JUNE)},
        assistant(text("Written."), JUNE + MINUTE, "m1"),
        user(tag, JUNE + 2 * MINUTE, "u2", origin={"kind": "channel", "server": "rc"}),
        assistant(call, JUNE + 3 * MINUTE, "m2"),
        {**user("", JUNE + 4 * MINUTE, "u3"), "message": {"role": "user", "content": [result]}},
        assistant(cut_off, JUNE + 5 * MINUTE, "m3"),
    ]


async def test_an_opened_session_has_its_history_at_the_times_it_was_written(
    tmp_path: Path,
) -> None:
    transcript("s1", conversation(), at=JUNE + 6 * MINUTE)
    device = Device(tmp_path)
    session = await device.open("s1")
    assert session["model"] == "claude-opus-5"

    events = await device.history("s1")
    shown = [(event["kind"], event["ts"]) for event in events]
    assert shown == [
        ("user_message", JUNE),
        ("assistant_text", JUNE + MINUTE),
        ("user_message", JUNE + 2 * MINUTE),
        ("tool_call", JUNE + 3 * MINUTE),
        ("tool_call", JUNE + 5 * MINUTE),
    ]
    app_s, finished, cut_off = events[2], events[3], events[4]
    assert (app_s["text"], app_s["source"]) == ("Run them", "remote")
    assert (finished["status"], finished["output"]) == ("succeeded", "3 passed")
    assert finished["duration_ms"] == MINUTE
    assert cut_off["status"] == "cancelled", "nothing runs in a session that is over"
    validator = event_validator()
    for event in events:
        validator.validate(event)


async def test_the_last_four_mebibytes_of_a_long_session_are_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert past_files.HISTORY_BYTES == 4 * 1024 * 1024
    monkeypatch.setattr(past_files, "HISTORY_BYTES", 2000)
    rows = [assistant(text(f"line {n}"), JUNE + n, f"m{n}") for n in range(50)]
    transcript("s1", [user("Count"), *rows])
    device = Device(tmp_path)
    await device.open("s1")
    said = [event["text"] for event in await device.history("s1")]
    assert said[-1] == "line 49" and 2 < len(said) < 12


@pytest.mark.parametrize("newest", ["-a", "-b", "-c"])
async def test_a_session_with_two_files_is_opened_from_the_one_the_page_shows(
    tmp_path: Path, newest: str
) -> None:
    for folder in ("-a", "-b", "-c"):
        at = JUNE + MINUTE if folder == newest else JUNE
        transcript("twice", [user(f"In {folder}", at)], at=at, folder=folder, cwd=f"/{folder}")
    device = Device(tmp_path)

    [row] = (await device.page())["sessions"]
    opened = await device.open("twice")

    assert (row["title"], row["cwd"]) == (f"In {newest}", f"/{newest}")
    assert (opened["title"], opened["cwd"]) == (row["title"], row["cwd"])


async def test_a_session_whose_id_is_no_id_is_not_looked_for(tmp_path: Path) -> None:
    transcript("s1", [user("Hello")])
    assert past.open_session("*") is None
    assert past.open_session("../-work-app/s1") is None
