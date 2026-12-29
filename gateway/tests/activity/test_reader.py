"""What a session is doing, read from its events: each kind of line, and what gives way to what."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from rc_gateway.activity.reader import SessionReader

from ..conftest import FIXTURE_DIR
from .events import START, Event, Timeline, asked, handed_to_a_shell, line

#: Longer than a line, of characters that take the most memory.
LONG = "\U0001f600" * 200


def read(*events: Event) -> SessionReader:
    reader = SessionReader()
    for event in events:
        reader.apply(event)
    return reader


def kind(reader: SessionReader) -> str | None:
    return None if reader.activity is None else reader.activity.kind


# ---- the kinds ----


def test_a_turn_that_has_only_begun_is_thinking() -> None:
    say = Timeline()
    reader = read(say.started())
    assert line(reader) == {"kind": "think", "at": say.now}


def test_a_running_call_is_the_step_with_what_it_acts_on_and_since_when() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "pytest -k refresh", started_at=START - 5))
    assert line(reader) == {
        "kind": "step",
        "tool_kind": "shell",
        "text": "pytest -k refresh",
        "at": START - 5,
    }


def test_a_command_goes_by_what_the_agent_says_it_is_for() -> None:
    say = Timeline()
    command = "cd /srv/api && uv run pytest tests/auth -q --maxfail=1"
    wrote = {"command": command, "description": "Run the auth tests"}
    reader = read(say.started(), say.tool("a", command, input=wrote))
    assert line(reader) == {
        "kind": "step",
        "tool_kind": "shell",
        "text": "Run the auth tests",
        "described": True,
        "at": say.now,
    }


def test_a_description_is_one_masked_line_like_any_other_text() -> None:
    say = Timeline()
    wrote = "\n  Log in with  --token ghp_0123456789abcdefghijABCDEFGHIJ456789 \nand go on"
    reader = read(say.started(), say.tool("a", "gh auth", input={"description": wrote}))
    assert line(reader)["text"] == "Log in with --token •••"  # type: ignore[index]
    reader.apply(say.tool("b", "make", input={"description": "x" * 200}))
    assert len(line(reader)["text"]) == 120  # type: ignore[index]


@pytest.mark.parametrize(
    "wrote",
    [None, {}, {"description": ""}, {"description": " \n "}, {"description": 7}, "Run the tests"],
)
def test_a_command_nobody_described_goes_by_its_first_line(wrote: object) -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "cd web && npm test", input=wrote))
    assert line(reader) == {
        "kind": "step",
        "tool_kind": "shell",
        "text": "npm test",
        "at": say.now,
    }


def test_a_command_an_agent_hands_to_a_shell_goes_by_itself() -> None:
    say, title = Timeline(), handed_to_a_shell("cd /srv/api && npm test")
    reader = read(say.started(), say.tool("a", title))
    assert line(reader) == {"kind": "step", "tool_kind": "shell", "text": "npm test", "at": say.now}
    reader.apply(say.approval("r", title))
    assert line(reader) == {"kind": "ask", "tool_kind": "shell", "text": "npm test", "at": say.now}


@pytest.mark.skipif(not FIXTURE_DIR.is_dir(), reason="protocol/fixtures is not in this checkout")
def test_what_codex_asks_to_run_is_the_command_and_not_the_shell() -> None:
    fixture = FIXTURE_DIR / "events" / "approval.codex-shared-pending.json"
    event = json.loads(fixture.read_text(encoding="utf-8"))
    assert event["title"] == event["input"]["command"], "a device titles it with the whole call"
    assert (line(read(event)) or {})["text"] == "npm run typecheck"


@pytest.mark.parametrize("tool_kind", ["mcp", "subagent", "read", "other"])
def test_only_a_command_goes_by_its_description(tool_kind: str) -> None:
    # An argument of that name says what another tool is given: the text of an issue, for one.
    say = Timeline()
    wrote = {"description": "The login test fails at midnight"}
    reader = read(say.started(), say.tool("a", "Issue", tool_kind=tool_kind, input=wrote))
    assert line(reader) == {"kind": "step", "tool_kind": tool_kind, "text": "Issue", "at": say.now}


def test_a_command_described_later_takes_the_description_and_keeps_its_time() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "npm test"))
    began = say.now
    assert reader.apply(say.tool("a", "npm test", input={"description": "Run the web tests"}))
    assert line(reader) == {
        "kind": "step",
        "tool_kind": "shell",
        "text": "Run the web tests",
        "described": True,
        "at": began,
    }


@pytest.mark.parametrize("status", ["succeeded", "failed", "cancelled"])
def test_a_call_that_ended_with_no_other_running_leaves_thinking(status: str) -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "make"), say.tool("a", "make", status=status))
    assert line(reader) == {"kind": "think", "at": say.now}


def test_of_several_calls_the_last_started_that_still_runs_is_the_step() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "one"), say.tool("b", "two"), say.tool("c", "three"))
    assert line(reader) == {"kind": "step", "tool_kind": "shell", "text": "three", "at": say.now}
    reader.apply(say.tool("c", "three", status="succeeded"))
    assert line(reader)["text"] == "two"  # type: ignore[index]
    reader.apply(say.tool("a", "one", status="succeeded"))
    assert line(reader)["text"] == "two"  # type: ignore[index]
    reader.apply(say.tool("b", "two", status="failed"))
    assert kind(reader) == "think"


def test_a_call_reported_again_keeps_its_place_and_its_time_and_takes_new_words() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "make"))
    began = say.now
    assert not reader.apply(say.tool("a", "make", output="still building"))
    reader.apply(say.tool("b", "ls"))
    assert not reader.apply(say.tool("a", "make all"))
    reader.apply(say.tool("b", "ls", status="succeeded"))
    assert line(reader) == {"kind": "step", "tool_kind": "shell", "text": "make all", "at": began}


def test_a_reply_that_streams_is_writing_until_it_is_whole() -> None:
    say = Timeline()
    reader = read(say.started(), say.writing("Let me "))
    began = say.now
    assert line(reader) == {"kind": "write", "at": began}
    assert not reader.apply(say.writing("look at the test."))
    reader.apply(say.said("Let me look at the test."))
    assert line(reader) == {"kind": "think", "at": say.now}


def test_a_call_that_starts_takes_over_from_writing_and_writing_from_a_call() -> None:
    say = Timeline()
    reader = read(say.started(), say.writing("Now "), say.tool("a", "make"))
    assert kind(reader) == "step"
    reader.apply(say.writing("While that runs, ", block_id="more"))
    assert kind(reader) == "write"
    # Output of a call that runs already is not a call that starts.
    reader.apply(say.tool("a", "make", output="cc main.c"))
    assert kind(reader) == "write"


def test_an_approval_is_asked_with_the_agents_reason_and_the_calls_kind() -> None:
    say = Timeline()
    reader = read(
        say.started(),
        say.tool("a", "uv sync"),
        say.approval("r", "uv sync", reason="Install the locked dependencies."),
    )
    assert line(reader) == {
        "kind": "ask",
        "tool_kind": "shell",
        "text": "Install the locked dependencies.",
        "at": say.now,
    }


def test_an_approval_without_a_reason_is_asked_with_what_it_acts_on() -> None:
    say = Timeline()
    reader = read(say.started(), say.approval("r", "src/auth/tokens.py", tool_kind="edit"))
    assert line(reader) == {"kind": "ask", "tool_kind": "edit", "text": "tokens.py", "at": say.now}
    # Why it asks is the device's to say (§5.7), and it did not.
    wrote = {"command": "uv sync", "description": "Install the dependencies"}
    reader = read(say.started(), say.approval("r", "uv sync", input=wrote))
    assert line(reader) == {"kind": "ask", "tool_kind": "shell", "text": "uv sync", "at": say.now}


def test_a_question_is_asked_with_its_first_prompt_and_no_kind_of_tool() -> None:
    say = Timeline()
    reader = read(say.started(), say.question("q", "Which clock should it use?"))
    assert line(reader) == {"kind": "ask", "text": "Which clock should it use?", "at": say.now}


@pytest.mark.parametrize("status", ["resolved", "expired"])
def test_an_answer_gives_way_to_what_the_ask_interrupted(status: str) -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "npm test"), say.approval("r", "npm test"))
    reader.apply(say.approval("r", "npm test", status=status))
    assert line(reader)["text"] == "npm test"  # type: ignore[index]
    assert kind(reader) == "step"
    reader.apply(say.tool("a", "npm test", status="succeeded"))
    reader.apply(say.question("q", "Go on?"))
    reader.apply(say.question("q", "Go on?", status=status))
    assert line(reader) == {"kind": "think", "at": say.now}


def test_of_several_asks_an_approval_comes_first_and_then_the_oldest() -> None:
    say = Timeline()
    reader = read(
        say.started(),
        say.question("q", "Which one?"),
        say.approval("r1", "first"),
        say.approval("r2", "second"),
    )
    assert line(reader)["text"] == "first"  # type: ignore[index]
    reader.apply(say.approval("r1", "first", status="resolved"))
    assert line(reader)["text"] == "second"  # type: ignore[index]
    reader.apply(say.approval("r2", "second", status="resolved"))
    assert line(reader)["text"] == "Which one?"  # type: ignore[index]


@pytest.mark.parametrize("stop_reason", ["completed", "interrupted"])
def test_a_turn_that_ended_or_was_stopped_leaves_the_last_thing_the_agent_said(
    stop_reason: str,
) -> None:
    say = Timeline()
    reader = read(
        say.started(),
        say.said("Let me look."),
        say.tool("a", "make"),
        say.said("**Fixed.** The build passes.\n\nMore below.", block_id="last"),
        say.completed(stop_reason),
    )
    assert line(reader) == {"kind": "reply", "text": "Fixed. The build passes.", "at": say.now}


def test_a_turn_that_said_nothing_leaves_nothing() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("Done."), say.completed())
    assert kind(reader) == "reply"
    reader.apply(say.started())
    reader.apply(say.tool("a", "make"))
    assert reader.apply(say.completed())
    assert line(reader) is None


def test_a_turn_that_failed_leaves_the_first_line_of_its_last_error() -> None:
    say = Timeline()
    reader = read(
        say.started(),
        say.said("Let me look."),
        say.error("retrying"),
        say.error("The agent process exited.\nTraceback …"),
        say.completed("error"),
    )
    assert line(reader) == {"kind": "failed", "text": "The agent process exited.", "at": say.now}
    reader.apply(say.started())
    reader.apply(say.completed("error"))
    assert line(reader) == {"kind": "failed", "at": say.now}


def test_the_error_of_one_block_is_not_the_turns() -> None:
    say = Timeline()
    reader = read(say.started(), say.error("not delivered", block_id="m"), say.completed("error"))
    assert line(reader) == {"kind": "failed", "at": say.now}


@pytest.mark.parametrize("resets_at", [START + 3_600_000, None])
def test_a_turn_the_usage_limit_ended_says_when_it_resets_if_anyone_knows(
    resets_at: int | None,
) -> None:
    say = Timeline()
    reader = read(
        say.started(),
        say.said("You've hit your limit."),
        say.error("usage limit"),
        say.completed("error", limit={"window_minutes": 300, "resets_at": resets_at}),
    )
    assert line(reader) == {"kind": "limit", "resets_at": resets_at, "at": say.now}


def test_a_question_after_the_turn_is_asked_and_then_the_outcome_is_back() -> None:
    """A63: the usage-limit menu comes once the turn is over."""
    say = Timeline()
    limited = say.completed("error", limit={"resets_at": None})
    reader = read(limited, say.question("q", "What do you want to do?"))
    assert kind(reader) == "ask"
    reader.apply(say.question("q", "What do you want to do?", status="resolved"))
    assert kind(reader) == "limit"


# ---- a sub-agent, an old event and a stray one ----


def test_a_sub_agents_events_are_passed_over_and_the_call_that_started_it_is_the_step() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("task", "Audit the clocks", tool_kind="subagent"))
    step = line(reader)
    for event in (
        say.said("Checking every call site.", block_id="s1", parent_block_id="task"),
        say.tool("s2", "rg time.time", parent_block_id="task"),
        say.event("thinking", block_id="s3", delta="…", done=False, parent_block_id="task"),
    ):
        assert not reader.apply(event)
    assert line(reader) == step
    assert reader.seq == say.seq
    reader.apply(say.tool("task", "Audit the clocks", tool_kind="subagent", status="succeeded"))
    reader.apply(say.completed())
    assert line(reader) is None, "what a sub-agent said is not what the agent said"


def test_a_sub_agents_approval_is_asked_like_any_other() -> None:
    """The person has to answer it, and a device sends no parent with it."""
    say = Timeline()
    reader = read(say.started(), say.tool("task", "Audit"), say.approval("r", "rm -r build"))
    assert line(reader)["text"] == "rm -r build"  # type: ignore[index]


def test_an_event_that_is_not_newer_changes_nothing() -> None:
    say = Timeline()
    started, old = say.started(), say.tool("a", "make")
    reader = read(started, say.tool("a", "make", status="succeeded"), say.completed())
    assert not reader.apply(old)
    assert not reader.apply({**old, "seq": reader.seq})
    assert not reader.apply({**old, "seq": None})
    assert line(reader) is None


def test_events_that_say_nothing_about_the_work_only_move_the_cursor() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "make"))
    step = line(reader)
    for event in (
        say.event("meta", title="A title", activity={"kind": "reply"}),
        say.event("queue", pending=[]),
        say.event("todos", items=[]),
        say.event("notice", level="info", text="Context was compacted."),
        say.event("resume", status="cancelled"),
        say.event("user_message", block_id="u", text="and the docs", source="remote"),
        say.event("of a kind nobody knows"),
    ):
        assert not reader.apply(event)
    assert line(reader) == step
    assert reader.seq == say.seq


def test_a_straggler_of_the_turn_before_starts_nothing() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "make"), say.said("Done."), say.completed())
    assert not reader.apply(say.tool("a", "make", output="…"))
    assert not reader.apply(say.writing("…"))
    assert line(reader)["text"] == "Done."  # type: ignore[index]


def test_a_call_no_turn_announced_is_the_step_all_the_same() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("Done."), say.completed(), say.tool("b", "make"))
    assert kind(reader) == "step"
    reader.apply(say.started())
    assert kind(reader) == "step", "the call belongs to the turn that is announced now"
    reader.apply(say.completed())
    assert line(reader) is None, "what the turn before said is not this one's"


def test_rows_between_the_state_and_the_start_of_a_turn_are_the_turns() -> None:
    """A terminal session the device is attached to: its rows may come before `turn_started`."""
    say = Timeline()
    reader = read(say.status("running"), say.said("On it."), say.tool("a", "make"), say.started())
    assert kind(reader) == "step"
    reader.apply(say.completed())
    assert line(reader) == {"kind": "reply", "text": "On it.", "at": say.now}


def test_an_error_alone_shows_no_work_and_no_failure() -> None:
    say = Timeline()
    reader = read(say.error("The branch could not be read."))
    assert line(reader) is None
    reader = read(say.started(), say.tool("a", "make"))
    assert not reader.apply(say.error("A retry was needed."))
    assert kind(reader) == "step"


def test_a_turn_that_never_ended_leaves_nothing_to_the_next() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("Half."), say.tool("a", "make"), say.approval("r", "x"))
    reader.apply(say.started())
    assert line(reader) == {"kind": "think", "at": say.now}
    reader.apply(say.completed())
    assert line(reader) is None


# ---- where nothing but the state says that a turn began or ended ----


def test_a_watched_terminal_session_is_read_from_its_status() -> None:
    """A7: it has no `turn_started` and no `turn_completed`."""
    say = Timeline()
    reader = read(say.status("running"))
    assert line(reader) == {"kind": "think", "at": say.now}
    reader.apply(say.tool("a", "make"))
    assert kind(reader) == "step"
    reader.apply(say.said("Built."))
    reader.apply(say.status("readonly"))
    assert line(reader) == {"kind": "reply", "text": "Built.", "at": say.now}


def test_a_watched_turn_failed_if_an_error_is_the_last_word_on_it() -> None:
    say = Timeline()
    reader = read(say.status("running"), say.said("Hm."), say.error("Please run /login"))
    assert kind(reader) == "think", "it may still go on"
    reader.apply(say.status("readonly"))
    failed = {"kind": "failed", "text": "Please run /login", "at": say.now}
    assert line(reader) == failed
    assert not reader.rest()
    assert line(reader) == failed


def test_a_watched_turn_that_failed_between_two_looks_at_its_file_is_told_as_well() -> None:
    """No `status` tells of it: at both looks the session was at rest."""
    say = Timeline()
    reader = read(asked(say), say.error("Please run /login"))
    assert line(reader) is None
    assert reader.rest()
    assert line(reader) == {"kind": "failed", "text": "Please run /login", "at": say.now}
    reader.apply(asked(say))
    reader.apply(say.said("Done."))
    assert not reader.rest()
    assert kind(reader) == "reply"
    reader.apply(asked(say))
    reader.apply(say.error("Overloaded"))
    assert reader.rest()
    assert line(reader) == {"kind": "failed", "text": "Overloaded", "at": say.now}


def test_a_watched_turn_that_began_before_anything_was_read_may_have_failed_as_well() -> None:
    say = Timeline()
    reader = read(say.tool("a", "make", status="failed"), say.error("Overloaded"))
    assert reader.rest()
    assert line(reader) == {"kind": "failed", "text": "Overloaded", "at": say.now}
    reader = read(say.said("Done."), say.error("A plugin."), say.completed())
    assert not reader.rest()
    assert kind(reader) == "reply", "its end is announced, and says that nothing went wrong"


def test_what_still_waits_for_the_person_is_shown_before_a_watched_turn_that_failed() -> None:
    say = Timeline()
    reader = read(say.status("running"), say.said("Done."), say.status("readonly"))
    for event in (asked(say), say.said("Hm."), say.error("cut off"), say.question("q", "Which?")):
        reader.apply(event)
    failed_at = say.now
    assert not reader.rest()
    assert line(reader) == {"kind": "ask", "text": "Which?", "at": failed_at}
    reader.apply(say.question("q", "Which?", status="answered"))
    assert line(reader) == {"kind": "failed", "text": "cut off", "at": failed_at}
    reader.apply(say.status("running"))
    reader.apply(say.status("readonly"))
    assert line(reader) is None, "what the failed turn said is not the next one's"


@pytest.mark.parametrize(
    "goes_on",
    [lambda say: say.said("On it."), lambda say: say.tool("b", "make"), asked],
    ids=["said", "called", "asked"],
)
def test_an_error_with_anything_after_it_is_not_how_a_watched_turn_ended(
    goes_on: Callable[[Timeline], Event],
) -> None:
    say = Timeline()
    reader = read(say.status("running"), say.said("On it."), say.error("cut off"), goes_on(say))
    reader.apply(say.status("readonly"))
    assert line(reader) == {"kind": "reply", "text": "On it.", "at": say.now}


@pytest.mark.parametrize("then", [lambda say: say.status("running"), asked], ids=["ran", "asked"])
def test_an_announced_turn_failed_if_its_end_says_so_and_not_for_an_error_in_or_after_it(
    then: Callable[[Timeline], Event],
) -> None:
    say = Timeline()
    reader = read(asked(say), say.started(), then(say), say.said("Done."), say.error("A plugin."))
    reader.apply(say.status("idle"))
    assert kind(reader) == "reply"
    reader.apply(say.completed())
    reader.apply(say.error("A plugin."))
    assert not reader.rest()
    assert kind(reader) == "reply"


def test_a_turn_announced_after_its_first_rows_is_an_announced_one() -> None:
    say = Timeline()
    reader = read(asked(say), say.status("running"), say.said("Done."), say.started())
    reader.apply(say.error("A plugin."))
    reader.apply(say.status("idle"))
    assert kind(reader) == "reply"


def test_an_announced_end_settles_a_turn_whose_beginning_was_not_read() -> None:
    say = Timeline()
    reader = read(say.status("running"), say.said("Done."), say.completed(), say.error("A plugin."))
    assert not reader.rest()
    assert kind(reader) == "reply"


def test_what_is_said_after_the_turn_is_the_last_thing_said() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("One."), say.completed())
    reader.apply(say.said("Two.", block_id="late"))
    said = say.now
    assert line(reader) == {"kind": "reply", "text": "Two.", "at": said}
    assert not reader.apply(say.status("idle"))
    assert not reader.rest()


def test_what_is_said_just_before_a_turn_is_announced_counts_for_it() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("One."), say.completed())
    reader.apply(say.said("Two.", block_id="early"))
    reader.apply(say.started())
    assert kind(reader) == "think"
    reader.apply(say.completed())
    assert line(reader) == {"kind": "reply", "text": "Two.", "at": say.now}


def test_a_second_word_on_the_same_end_adds_nothing() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("Done."), say.status("idle"))
    done = line(reader)
    assert done is not None
    assert not reader.apply(say.completed())
    assert not reader.apply(say.status("idle"))
    assert not reader.rest()
    assert line(reader) == done


def test_what_is_said_after_an_error_does_not_take_the_reason_from_an_announced_turn() -> None:
    say = Timeline()
    reader = read(say.started(), say.error("overloaded"), say.said("Hm."), say.completed("error"))
    assert line(reader) == {"kind": "failed", "text": "overloaded", "at": say.now}


def test_a_turn_that_is_called_failed_after_the_state_rested_did_fail() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("Hm."), say.error("overloaded"), say.status("idle"))
    assert kind(reader) == "reply"
    reader.apply(say.completed("error"))
    assert line(reader) == {"kind": "failed", "text": "overloaded", "at": say.now}


def test_a_session_whose_agent_was_lost_has_failed() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("Hm."))
    reader.apply(say.status("error", detail="agent connection lost"))
    failed = {"kind": "failed", "text": "agent connection lost", "at": say.now}
    assert line(reader) == failed
    reader.apply(say.completed("error"))
    assert line(reader) == failed, "an end that says less does not take the reason away"


def test_a_device_that_says_the_session_is_at_rest_ends_a_turn_whose_end_was_lost() -> None:
    say = Timeline()
    reader = read(say.started(), say.said("Nearly there."), say.tool("a", "make"))
    assert reader.rest()
    assert line(reader) == {"kind": "reply", "text": "Nearly there.", "at": say.now}


def test_a_session_nobody_has_read_yet_has_no_line() -> None:
    reader = SessionReader()
    assert line(reader) is None
    assert not reader.rest()
    assert line(reader) is None


# ---- what a device may get wrong ----


@pytest.mark.parametrize(
    "event",
    [
        {"seq": 1, "ts": 1, "kind": "tool_call"},
        {"seq": 1, "ts": 1, "kind": "tool_call", "status": "running", "block_id": 7},
        {"seq": 1, "ts": 1, "kind": "tool_call", "status": "running", "block_id": ""},
        {"seq": 1, "ts": 1, "kind": "approval", "status": "pending"},
        {"seq": 1, "ts": 1, "kind": "question", "status": "pending", "request_id": "q"},
        {"seq": 1, "ts": 1, "kind": "question", "status": "pending", "questions": ["?"]},
        {"seq": 1, "ts": 1, "kind": "assistant_text", "done": True, "text": 5},
        {"seq": 1, "ts": 1, "kind": "turn_completed", "limit": "soon"},
        {"seq": 1, "ts": 1, "kind": "turn_completed", "limit": {"resets_at": "soon"}},
        {"seq": 1, "ts": None, "kind": "turn_started"},
        {"seq": 1, "ts": 1, "kind": ["turn_started"]},
        {"seq": True, "ts": 1, "kind": "turn_started"},
    ],
)
def test_an_event_that_is_not_what_it_should_be_does_no_harm(event: dict[str, Any]) -> None:
    reader = SessionReader()
    reader.apply(event)
    found = line(reader)
    assert found is None or isinstance(found["at"], int)


def test_an_unknown_kind_of_tool_is_another_one() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", "x", tool_kind="teleport"))
    assert line(reader)["tool_kind"] == "other"  # type: ignore[index]


# ---- how much a session may hold ----


def test_as_many_calls_as_an_agent_has_at_once_are_all_kept() -> None:
    """A lead with that many sub-agents: whichever is left, the line is one that still runs."""
    say = Timeline()
    names = [f"Review part {number} of the branch" for number in range(17)]
    reader = read(say.started(), *(say.tool(name, name, tool_kind="subagent") for name in names))
    for name in reversed(names):
        assert line(reader)["text"] == name  # type: ignore[index]
        reader.apply(say.tool(name, name, tool_kind="subagent", status="succeeded"))
    assert kind(reader) == "think"


def test_a_session_that_holds_too_much_lets_go_of_what_it_would_show_last() -> None:
    say = Timeline()
    reader = read(say.started(), say.tool("a", LONG), say.approval("first", "uv sync"))
    for number in range(50):
        reader.apply(say.approval(f"r{number}", LONG))
        reader.apply(say.tool(f"t{number}", LONG))
    assert line(reader)["text"] == "uv sync"  # type: ignore[index]
    reader.apply(say.approval("first", "uv sync", status="resolved"))
    assert line(reader)["at"] == START + 4000, "the one asked next"  # type: ignore[index]
    for number in range(50):
        reader.apply(say.approval(f"r{number}", LONG, status="resolved"))
    assert kind(reader) == "think", "requests come first, and left the calls no room"
    reader.apply(say.tool("b", "npm test"))
    assert line(reader)["text"] == "npm test"  # type: ignore[index]
