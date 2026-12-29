"""A failed request of a Claude in a terminal is an `error`, said once, and never a reply.

The device reads such a session from its transcript, where Claude Code files what it says of the
failure as an assistant row of its own making: marked `isApiErrorMessage`, one text block under an
id of its own, the kind in `error` and the HTTP status, where there was one, in `apiErrorStatus`.
The rows below have the shape of those recorded on a real machine (Claude Code 2.1.318 to 2.1.357:
the usage limit, a login refused or run out, a request the safeguards refused). There the failure
was always the end of its turn, and what came next always the prompt of another; a turn that goes
on after one is from the program's own text, and the tests that play it say so.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.base import Emit
from rc_client.agents.claude.holders import Holder, HolderScan
from rc_client.agents.claude.transcripts import TranscriptTailer
from rc_client.channel import turnhook
from rc_client.sessions import attach as attach_module
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions.limits import FIVE_HOURS, LimitStop
from tests.limit_helpers import quick
from tests.test_claude_subagents import (
    TASK_NOTIFICATION,
    MirrorHarness,
    assistant,
    channel_echo,
    user_row,
)
from tests.test_claude_subagents import mirrored as mirrored

LIMIT = "You've hit your 5-hour limit · resets 1:20pm (UTC)"
LOGIN = "Please run /login · API Error: 403 forbidden"
OVERLOADED = "API Error: 529 Overloaded"
CUT_OFF = "API Error: Connection lost mid-response. The response above may be incomplete."
RESETS_AT = 1788963600


def failed(
    words: str = OVERLOADED,
    kind: str | None = "server_error",
    status: int | None = None,
    name: str = "f1",
    **extra: Any,
) -> dict[str, Any]:
    """The row the CLI files for a request that failed before the response had made a call."""
    row: dict[str, Any] = {
        "parentUuid": "u1",
        "isSidechain": False,
        "type": "assistant",
        "uuid": name,
        "timestamp": "2026-12-20T09:00:00.000Z",
        "message": {
            "id": f"msg-{name}",
            "type": "message",
            "role": "assistant",
            "model": "<synthetic>",
            "stop_reason": "stop_sequence",
            "stop_sequence": "",
            "usage": {"input_tokens": 0, "output_tokens": 0},
            "content": [{"type": "text", "text": words}],
        },
        "isApiErrorMessage": True,
        "failedResponseHadNoToolCall": True,
        "version": "2.1.354",
        **extra,
    }
    if kind is not None:
        row["error"] = kind
    if status is not None:
        row["apiErrorStatus"] = status
    return row


def limited(name: str = "f1") -> dict[str, Any]:
    quota = {"rateLimitType": "five_hour", "resetsAt": RESETS_AT, "status": "rejected"}
    return failed(LIMIT, "rate_limit", 429, name, quotaLimits=quota)


def unsaid(row: dict[str, Any]) -> dict[str, Any]:
    """The row without the CLI's word on whether the response had made a call, as older ones are."""
    return {name: value for name, value in row.items() if name != "failedResponseHadNoToolCall"}


def refused() -> dict[str, Any]:
    """What the safeguards turned down: no such word on it either, and no call."""
    row = unsaid(failed("API Error: the request was flagged.", "invalid_request"))
    row["message"]["stop_reason"] = "refusal"
    return row


def cut_off() -> dict[str, Any]:
    """A response that broke off after a call it had made, which no recorded row is."""
    return unsaid(failed(CUT_OFF))


def call(call_id: str = "toolu_1") -> dict[str, Any]:
    block = {"type": "tool_use", "id": call_id, "name": "Bash", "input": {"command": "make"}}
    message = {"id": f"msg-{call_id}", "content": [block], "stop_reason": "tool_use"}
    return {"type": "assistant", "uuid": f"row-{call_id}", "message": message}


def answered(call_id: str = "toolu_1") -> dict[str, Any]:
    block = {"type": "tool_result", "tool_use_id": call_id, "content": "ok"}
    return {"type": "user", "uuid": f"done-{call_id}", "message": {"content": [block]}}


def queue(operation: str, content: str = "") -> dict[str, Any]:
    return {"type": "queue-operation", "operation": operation, "content": content}


def reader() -> TranscriptTailer:
    return TranscriptTailer(path="/nonexistent", cwd="/repo")


def read(tailer: TranscriptTailer, *rows: dict[str, Any]) -> list[Emit]:
    return [emit for row in rows for emit in tailer.translate(row)]


def told(emits: list[Emit]) -> list[tuple[str, Any]]:
    """What the timeline gets, in order: a row and its words, or how far a call is."""
    says = {
        "user_message": "text",
        "assistant_text": "text",
        "error": "message",
        "tool_call": "status",
    }
    return [(emit.kind, emit.fields[says[emit.kind]]) for emit in emits if emit.kind in says]


def standing(tailer: TranscriptTailer) -> tuple[bool, str, LimitStop | None]:
    """Whether a turn is under way, and how the last one ended."""
    return tailer.busy, tailer.stop_reason, tailer.limit


ENDED = (False, "error", None)
UNDER_WAY = (True, "completed", None)
COMPLETED = (False, "completed", None)

# What a real session's file had after such a row, and who began the turn it starts.
NEXT_TURNS = [
    pytest.param([user_row("and then?", "u2")], "terminal", id="words typed afterwards"),
    pytest.param(
        [queue("enqueue", "and then?"), queue("dequeue"), user_row("and then?", "u2")],
        "terminal",
        id="words the terminal had queued",
    ),
    pytest.param(
        [queue("enqueue"), queue("dequeue"), channel_echo("m-1", "and then?")],
        "remote",
        id="a message from an app",
    ),
    pytest.param(
        [
            queue("enqueue", TASK_NOTIFICATION),
            queue("dequeue"),
            user_row(
                TASK_NOTIFICATION,
                "u2",
                promptSource="system",
                origin={"kind": "task-notification"},
            ),
        ],
        "agent",
        id="a task that reported",
    ),
    pytest.param(
        [
            queue("enqueue"),
            queue("dequeue"),
            {"type": "system", "subtype": "informational", "content": "Continuing."},
            user_row(
                "Continue where you left off.",
                "u2",
                isMeta=True,
                promptSource="system",
                origin={"kind": "auto-continuation"},
            ),
        ],
        "agent",
        id="the CLI going on by itself",
    ),
]


# ------------------------------------------------------------------ the reader


@pytest.mark.parametrize(
    "row",
    [
        pytest.param(failed(LOGIN, "authentication_failed", 403), id="a login refused"),
        pytest.param(
            failed("Login expired · Sign in again to continue", "authentication_failed"),
            id="a login that ran out",
        ),
        pytest.param(failed(OVERLOADED, "server_error", 529), id="an overloaded server"),
        pytest.param(refused(), id="a request refused"),
        pytest.param(failed("API Error: Connection error.", "unknown"), id="no connection"),
        pytest.param(
            failed("The model's tool call could not be parsed (retry also failed).", None),
            id="a failure the CLI gives no kind",
        ),
    ],
)
def test_a_failed_request_is_an_error_and_ends_the_turn(row: dict[str, Any]) -> None:
    tailer = reader()
    emits = read(tailer, user_row("go", "u1"), row)
    words = row["message"]["content"][0]["text"]
    assert told(emits) == [("user_message", "go"), ("error", words)]
    assert standing(tailer) == ENDED


def test_the_usage_limit_is_said_the_same_way_and_carries_its_reset() -> None:
    tailer = reader()
    emits = read(tailer, user_row("go", "u1"), limited())
    assert told(emits) == [("user_message", "go"), ("error", LIMIT)]
    assert standing(tailer) == (False, "error", LimitStop(FIVE_HOURS, RESETS_AT * 1000))


@pytest.mark.parametrize("row", [failed(), refused()], ids=["overloaded", "refused"])
def test_a_request_that_fails_in_the_middle_of_a_turn_ends_it_and_leaves_what_was_done(
    row: dict[str, Any],
) -> None:
    tailer = reader()
    emits = read(tailer, user_row("go", "u1"), call(), answered(), row)
    assert told(emits) == [
        ("user_message", "go"),
        ("tool_call", "running"),
        ("tool_call", "succeeded"),
        ("error", row["message"]["content"][0]["text"]),
    ]
    assert standing(tailer) == ENDED


@pytest.mark.parametrize(("rows", "trigger"), NEXT_TURNS)
def test_what_follows_a_failure_is_another_turn(rows: list[dict[str, Any]], trigger: str) -> None:
    tailer = reader()
    emits = read(tailer, user_row("go", "u1"), failed(), *rows)
    assert [said for kind, said in told(emits) if kind == "error"] == [OVERLOADED]
    assert (standing(tailer), tailer.turn_trigger) == (UNDER_WAY, trigger)
    read(tailer, assistant("end_turn"))
    assert standing(tailer) == COMPLETED


def test_a_call_the_broken_response_had_made_keeps_the_turn_going() -> None:
    """From the program: it runs the call all the same, and asks again with its result."""
    tailer = reader()
    emits = read(tailer, user_row("go", "u1"), call(), cut_off())
    assert told(emits)[1:] == [("tool_call", "running"), ("error", CUT_OFF)]
    assert standing(tailer) == UNDER_WAY
    read(tailer, answered())
    assert standing(tailer) == UNDER_WAY
    read(tailer, assistant("end_turn"))
    assert standing(tailer) == COMPLETED


def test_a_turn_that_goes_on_and_fails_again_ends_there() -> None:
    tailer = reader()
    emits = read(tailer, user_row("go", "u1"), call(), cut_off(), answered(), failed(name="f2"))
    assert [said for kind, said in told(emits) if kind == "error"] == [CUT_OFF, OVERLOADED]
    assert standing(tailer) == ENDED


def test_a_call_read_before_the_turn_was_known_counts_as_well() -> None:
    """The device may begin to read in the middle of a turn."""
    tailer = reader()
    read(tailer, call(), cut_off())
    assert standing(tailer) == UNDER_WAY


def test_a_call_another_turn_left_open_keeps_no_later_one_going() -> None:
    tailer = reader()
    stopped = user_row("[Request interrupted by user for tool use]", "u2")
    read(tailer, user_row("go", "u1"), call(), stopped, user_row("again", "u3"), cut_off())
    assert standing(tailer) == ENDED


@pytest.mark.parametrize(
    "row", [failed(), unsaid(limited())], ids=["no call of its own", "the usage limit"]
)
def test_a_failure_with_nothing_left_to_run_ends_the_turn_whatever_is_open(
    row: dict[str, Any],
) -> None:
    """From the program: it may take a call it filed back, and no result comes for that one."""
    tailer = reader()
    read(tailer, user_row("go", "u1"), call(), row)
    assert (tailer.busy, tailer.stop_reason) == (False, "error")


def test_a_turn_answered_after_its_failure_ends_as_the_answer_does() -> None:
    """From the program: a call quick enough to be done before its response broke off."""
    tailer = reader()
    emits = read(tailer, channel_echo("m-1", "go"), failed(), assistant("end_turn"))
    assert told(emits) == [("error", OVERLOADED), ("assistant_text", "ok")]
    assert standing(tailer) == COMPLETED

    read(tailer, channel_echo("m-2", "go"), failed(), call())
    assert (standing(tailer), tailer.turn_trigger) == (UNDER_WAY, "remote")


def test_a_subagents_failure_in_the_sessions_own_file_is_its_own_words() -> None:
    """No file recorded has one; the row says itself that it is not the main thread's."""
    tailer = reader()
    emits = read(tailer, user_row("go", "u1"), call(), failed(isSidechain=True))
    assert told(emits)[2:] == [("assistant_text", OVERLOADED)]
    assert standing(tailer) == UNDER_WAY


def test_a_failure_is_cut_where_a_driven_one_is_and_may_say_nothing() -> None:
    [said] = read(reader(), failed("x" * 5000))
    assert said.fields == {"message": "x" * 2000}
    tailer = reader()
    assert read(tailer, user_row("go", "u1"), failed(""))[1:] == []
    assert standing(tailer) == ENDED


def test_a_file_read_from_its_start_says_what_it_said_as_it_grew(tmp_path: Path) -> None:
    path = tmp_path / "sess-1.jsonl"
    path.write_text("", encoding="utf-8")
    live = TranscriptTailer(path=str(path), cwd="/repo")
    grown: list[Emit] = []
    for row in (
        *(user_row("go", "u1"), call(), cut_off(), answered(), failed(name="f2")),
        *(user_row("again", "u2"), assistant("end_turn"), user_row("more", "u3")),
        failed(LOGIN, "authentication_failed", 403, "f3"),
    ):
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        grown += read(live, *live.read_new())

    again = TranscriptTailer(path=str(path), cwd="/repo")
    assert told(read(again, *again.read_new())) == told(grown)
    assert [said for kind, said in told(grown) if kind == "error"] == [CUT_OFF, OVERLOADED, LOGIN]
    assert standing(again) == standing(live) == ENDED


# ------------------------------------------------- the sessions that are read


async def hear(mirrored: MirrorHarness, kind: str, words: str) -> None:
    """The `StopFailure` hook of the main thread, from what the CLI hands it to the session."""
    frame = turnhook.frame(
        {
            "session_id": "sess-1",
            "hook_event_name": "StopFailure",
            "error": kind,
            "last_assistant_message": words,
        }
    )
    heard = attach_module._turn_hook(frame) if frame is not None else None
    if heard is not None:
        await mirrored.hub.attach_turn(heard)


@pytest.mark.parametrize("hook_first", [True, False], ids=["the hook first", "the row first"])
@pytest.mark.parametrize(
    ("kind", "row"),
    [
        ("rate_limit", limited()),
        ("authentication_failed", failed(LOGIN, "authentication_failed", 403)),
        ("server_error", failed(OVERLOADED, "server_error", 529)),
    ],
)
async def test_an_attached_session_says_a_failure_once_whatever_tells_of_it(
    mirrored: MirrorHarness,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    row: dict[str, Any],
    hook_first: bool,
) -> None:
    quick(monkeypatch)
    words = row["message"]["content"][0]["text"]
    await mirrored.attach()
    mirrored.write([user_row("go", "u1")])
    await mirrored.mirror.tail_once()
    if hook_first:
        await hear(mirrored, kind, words)
    mirrored.write([row])
    await mirrored.mirror.tail_once()
    if not hook_first:
        await hear(mirrored, kind, words)
    await mirrored.mirror.tail_once()

    assert [event["message"] for event in mirrored.events("error")] == [words]
    assert mirrored.events("assistant_text") == []
    [ended] = mirrored.events("turn_completed")
    assert (ended["stop_reason"], "limit" in ended) == ("error", kind == "rate_limit")


@pytest.mark.parametrize("together", [True, False], ids=["in one read", "in two reads"])
@pytest.mark.parametrize(("rows", "trigger"), NEXT_TURNS)
async def test_the_turn_after_a_failure_is_shown_running(
    mirrored: MirrorHarness, rows: list[dict[str, Any]], trigger: str, together: bool
) -> None:
    entry = await mirrored.attach()
    mirrored.write([user_row("go", "u1")])
    await mirrored.mirror.tail_once()
    mirrored.write([failed()])
    if not together:
        await mirrored.mirror.tail_once()
        assert [end["stop_reason"] for end in mirrored.events("turn_completed")] == ["error"]
    mirrored.write(rows)
    await mirrored.mirror.tail_once()
    assert entry.session.state == "running"
    assert len(mirrored.events("error")) == 1
    if not together:
        assert mirrored.events("turn_started")[-1]["trigger"] == trigger

    mirrored.write([assistant("end_turn")])
    await mirrored.mirror.tail_once()
    assert mirrored.events("turn_completed")[-1]["stop_reason"] == "completed"
    assert len(mirrored.events("turn_completed")) == len(mirrored.events("turn_started"))


async def test_a_terminal_the_device_only_watches_says_it_once_and_rests(
    mirrored: MirrorHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def one_holder() -> HolderScan:
        holder = Holder(
            pid=4242,
            identity=(4242, "a"),
            session_id="sess-1",
            cwd=mirrored.cwd,
            attachable=False,
        )
        return HolderScan(holders=[holder], complete=True)

    monkeypatch.setattr(mirror_module, "scan_holders", one_holder)
    await mirrored.mirror.scan_once()
    session = mirrored.hub.entry("sess-1").session
    mirrored.write([user_row("go", "u1")])
    await mirrored.mirror.tail_once()
    assert (session.control, session.state) == ("terminal", "running")

    mirrored.write([failed(LOGIN, "authentication_failed", 403)])
    await mirrored.mirror.tail_once()
    assert session.state == "readonly"
    assert [event["message"] for event in mirrored.events("error")] == [LOGIN]
    assert mirrored.events("assistant_text") == []


async def test_a_subagents_failure_is_in_its_own_file_and_ends_nothing(
    mirrored: MirrorHarness,
) -> None:
    entry = await mirrored.attach()
    mirrored.write([user_row("go", "u1"), call("toolu_agent")])
    mirrored.subagent("agent-1", [assistant("tool_use"), failed(isSidechain=True)])
    await mirrored.mirror.tail_once()
    assert entry.session.state == "running"

    mirrored.write([answered("toolu_agent"), assistant("end_turn")])
    await mirrored.mirror.tail_once()
    assert mirrored.events("error") == []
    assert [end["stop_reason"] for end in mirrored.events("turn_completed")] == ["completed"]
