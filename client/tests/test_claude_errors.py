"""A request to the API that failed is an `error`, said once, and never a reply.

Claude Code answers for such a request itself: a message it makes up, under an
id of its own, with one text block and what went wrong in
`AssistantMessage.error`, and then a result with the same words. That is the
shape of every such message recorded on a real machine (Claude Code 2.1.318 to
2.1.354: the usage limit, a login that ran out, a request that was not valid).
There the failure was always the end of its turn. A turn that goes on after one
is from the program's own text: where a response broke off after a call, it runs
the call and asks again with its result.
"""

from __future__ import annotations

from typing import Any

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    StreamEvent,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from rc_client.agents.base import Emit
from rc_client.agents.claude.translate import ClaudeTranslator
from tests import test_claude_transcript_errors as transcript
from tests.test_claude_subagents import DrivenHarness
from tests.test_claude_subagents import assistant as transcript_row
from tests.test_claude_subagents import driven as driven

LIMIT = "You've hit your session limit · resets 2:20pm (UTC)"
OVERLOADED = "API Error: 529 Overloaded"
CUT_OFF = "API Error: Connection lost mid-response. The response above may be incomplete."
SUBAGENT = "toolu_agent"


def api_error(words: str = LIMIT, kind: Any = "rate_limit", parent: str | None = None) -> Any:
    return AssistantMessage(
        content=[TextBlock(text=words)],
        model="<synthetic>",
        parent_tool_use_id=parent,
        error=kind,
        message_id="6f0c2a9e-7a41-4f0e-9d38-5b1f0a6c2d11",
        stop_reason="stop_sequence",
    )


def reply(words: str) -> Any:
    return AssistantMessage(
        content=[TextBlock(text=words)], model="claude-opus-5-5", message_id="msg_after"
    )


def call() -> Any:
    block = ToolUseBlock(id="toolu_1", name="Bash", input={"command": "make"})
    return AssistantMessage(content=[block], model="claude-opus-5-5", message_id="msg_call")


def answered() -> Any:
    return UserMessage(content=[ToolResultBlock(tool_use_id="toolu_1", content="ok")])


def streamed(words: str) -> list[Any]:
    """The start of a reply that never came to its end."""
    delta = {"type": "text_delta", "text": words}
    events: list[dict[str, Any]] = [
        {"type": "message_start", "message": {"id": "msg_half"}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text"}},
        {"type": "content_block_delta", "index": 0, "delta": delta},
    ]
    return [StreamEvent(uuid="u", session_id="s", event=event) for event in events]


def result(words: str | None, status: int | None = None, **fields: Any) -> ResultMessage:
    """How the CLI ends the turn: `success` as its subtype, whether or not it was one."""
    ending: dict[str, Any] = {"subtype": "success", "is_error": True, **fields}
    return ResultMessage(
        duration_ms=1200,
        duration_api_ms=900,
        num_turns=1,
        session_id="sess-1",
        result=words,
        api_error_status=status,
        **ending,
    )


def done(words: str) -> ResultMessage:
    return result(words, is_error=False)


def played(translator: ClaudeTranslator, *messages: Any) -> list[Emit]:
    return [emit for message in messages for emit in translator.feed(message)]


def told(emits: list[Emit]) -> list[tuple[str, Any]]:
    """What the timeline gets, in order: a row and its words, or how a call or the turn went."""
    says = {
        "assistant_text": "text",
        "tool_call": "status",
        "error": "message",
        "turn_completed": "stop_reason",
    }
    return [(emit.kind, emit.fields[says[emit.kind]]) for emit in emits]


# A failure that the turn gets over, and what the timeline has of it.
GOT_OVER = [call(), api_error(CUT_OFF, "server_error"), answered()]
GOT_OVER_TOLD = [("tool_call", "running"), ("error", CUT_OFF), ("tool_call", "succeeded")]


@pytest.mark.parametrize(
    ("kind", "status", "words"),
    [
        ("rate_limit", 429, LIMIT),
        ("authentication_failed", 403, "Please run /login · API Error: 403 forbidden"),
        ("invalid_request", None, "Prompt is too long"),
        ("server_error", 529, OVERLOADED),
        ("model_not_found", 404, "There's an issue with the selected model."),
        ("unknown", None, "API Error: Connection error."),
    ],
)
def test_a_failed_request_is_an_error_and_not_a_reply(
    kind: str, status: int | None, words: str
) -> None:
    emits = played(ClaudeTranslator(), api_error(words, kind), result(words, status))
    assert told(emits) == [("error", words), ("turn_completed", "error")]


def test_a_result_without_words_ends_in_those_of_the_failed_request() -> None:
    translator = ClaudeTranslator()
    ending = result(None, subtype="error_during_execution")
    assert told(played(translator, api_error(), ending)) == [
        ("error", LIMIT),
        ("turn_completed", "error"),
    ]
    # They were that turn's, and are not said again at the end of another.
    assert told(played(translator, reply("Done."), done("Done."))) == [
        ("assistant_text", "Done."),
        ("turn_completed", "completed"),
    ]


def test_a_turn_the_person_stopped_still_says_which_request_failed() -> None:
    translator = ClaudeTranslator()
    translator.mark_interrupted()
    emits = played(translator, api_error(), result(None, subtype="error_during_execution"))
    assert told(emits) == [("error", LIMIT), ("turn_completed", "interrupted")]


def test_a_turn_that_goes_on_says_a_failure_once_where_it_happened() -> None:
    emits = played(ClaudeTranslator(), *GOT_OVER, reply("Done."), done("Done."))
    assert told(emits) == [
        *GOT_OVER_TOLD,
        ("assistant_text", "Done."),
        ("turn_completed", "completed"),
    ]


@pytest.mark.parametrize("words", [OVERLOADED, CUT_OFF], ids=["another failure", "the same again"])
def test_a_turn_that_goes_on_and_fails_ends_with_that_failure_said_once(words: str) -> None:
    emits = played(
        ClaudeTranslator(), *GOT_OVER, api_error(words, "server_error"), result(words, 529)
    )
    assert told(emits) == [*GOT_OVER_TOLD, ("error", words), ("turn_completed", "error")]


@pytest.mark.parametrize(
    "before",
    [
        pytest.param([], id="on its own"),
        pytest.param([*GOT_OVER, reply("Almost.")], id="after one the turn got over"),
        pytest.param([api_error(), result(LIMIT, 429)], id="after a turn that ended with one"),
    ],
)
def test_a_failure_that_only_the_result_tells_is_said_at_the_end(before: list[Any]) -> None:
    """The CLI begins some turns by itself, so the last one's end is all that comes before them."""
    emits = played(ClaudeTranslator(), *before, result(CUT_OFF))
    assert told(emits)[-2:] == [("error", CUT_OFF), ("turn_completed", "error")]


@pytest.mark.parametrize(
    ("messages", "says"),
    [
        ([result(LIMIT, 429)], [("error", LIMIT), ("turn_completed", "error")]),
        (
            [reply("Done."), done("Done.")],
            [("assistant_text", "Done."), ("turn_completed", "completed")],
        ),
    ],
    ids=["one that fails", "one that does not"],
)
def test_a_turn_that_ended_without_a_result_leaves_nothing_to_the_next(
    messages: list[Any], says: list[tuple[str, Any]]
) -> None:
    translator = ClaudeTranslator()
    assert told(played(translator, api_error())) == [("error", LIMIT)]
    translator.begin_turn()
    assert told(played(translator, *messages)) == says


@pytest.mark.parametrize(
    ("messages", "rows"),
    [
        pytest.param(
            [api_error(OVERLOADED, "server_error"), result(OVERLOADED, 529)],
            [transcript.failed()],
            id="it ends with the failure",
        ),
        pytest.param(
            [api_error(f"{OVERLOADED}\n", "server_error"), result(f"{OVERLOADED}\n", 529)],
            [transcript.failed(f"{OVERLOADED}\n")],
            id="its words end in a line break",
        ),
        pytest.param(
            [*GOT_OVER, reply("ok"), done("ok")],
            [transcript.call(), transcript.cut_off(), transcript.answered(), transcript_row(None)],
            id="it goes on",
        ),
        pytest.param(
            [*GOT_OVER, api_error(OVERLOADED, "server_error"), result(OVERLOADED, 529)],
            [transcript.call(), transcript.cut_off(), transcript.answered(), transcript.failed()],
            id="it goes on and fails",
        ),
    ],
)
def test_a_session_read_from_its_transcript_tells_the_turn_alike(
    messages: list[Any], rows: list[dict[str, Any]]
) -> None:
    [*driven_rows, (ending, _)] = told(played(ClaudeTranslator(), *messages))
    assert ending == "turn_completed"
    assert transcript.told(transcript.read(transcript.reader(), *rows)) == driven_rows


def test_a_subagents_failed_request_stays_among_what_the_subagent_said() -> None:
    [said] = ClaudeTranslator().feed(api_error(parent=SUBAGENT))
    assert (said.kind, said.fields["text"]) == ("assistant_text", LIMIT)
    assert said.fields["parent_block_id"] == SUBAGENT

    # As recorded: the subagent met the same limit between the two messages of its parent.
    emits = played(ClaudeTranslator(), api_error(), api_error(parent=SUBAGENT), result(LIMIT, 429))
    assert told(emits) == [
        ("error", LIMIT),
        ("assistant_text", LIMIT),
        ("turn_completed", "error"),
    ]


def test_the_words_of_a_failed_request_are_none_that_were_streamed() -> None:
    """The CLI makes the message up, so no delta ever carried its words.

    What a reply had streamed when its request failed is the agent's own, under
    the reply's id: the failure neither finishes that block nor takes it back.
    """
    begun = "I will start with"
    translator = ClaudeTranslator()
    half = played(translator, *streamed(begun))
    assert half == [Emit("assistant_text", {"block_id": "msg_half:0", "delta": begun}, delta=True)]

    emits = played(translator, api_error(), result(LIMIT, 429))
    assert told(emits) == [("error", LIMIT), ("turn_completed", "error")]
    assert "block_id" not in emits[0].fields


def test_the_words_of_a_failed_request_are_cut_as_a_results_are() -> None:
    page = "a very long reason " * 200
    emits = played(ClaudeTranslator(), api_error(page), result(None))
    assert told(emits)[0] == ("error", page[:2000])


# ---------------------------------------------------------------- the session


async def test_a_driven_turn_the_limit_ended_shows_its_words_once(driven: DrivenHarness) -> None:
    await driven.open_turn()
    for message in (api_error(), result(LIMIT, 429)):
        await driven.runner._consume(message)
    assert driven.events("assistant_text") == []
    assert [event["message"] for event in driven.events("error")] == [LIMIT]
    [end] = driven.events("turn_completed")
    assert end["stop_reason"] == "error"
    assert end["limit"] == {"resets_at": None}


async def test_a_driven_turn_says_a_failure_when_it_happens_and_goes_on(
    driven: DrivenHarness,
) -> None:
    await driven.open_turn()
    for message in GOT_OVER[:2]:
        await driven.runner._consume(message)
    [failure] = driven.events("error")
    assert failure["message"] == CUT_OFF
    assert driven.channel.session.state == "running"

    for message in (*GOT_OVER[2:], reply("Done."), done("Done.")):
        await driven.runner._consume(message)
    assert len(driven.events("error")) == 1
    [said], [end] = driven.events("assistant_text"), driven.events("turn_completed")
    assert failure["seq"] < said["seq"] < end["seq"]
    assert end["stop_reason"] == "completed"


async def test_a_failure_stands_below_the_half_reply_it_cut_off(driven: DrivenHarness) -> None:
    """What was streamed just before is still on its way out when the failure comes."""
    await driven.open_turn()
    failure = api_error(CUT_OFF, "server_error")
    for message in (*streamed("I will start with"), failure, result(CUT_OFF)):
        await driven.runner._consume(message)
    [half], [error] = driven.events("assistant_text"), driven.events("error")
    assert half["seq"] < error["seq"]


async def test_a_message_starts_a_turn_that_knows_nothing_of_the_last(
    driven: DrivenHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def taken(prompt: str) -> None:
        assert prompt == "Try again"

    monkeypatch.setattr(driven.client, "query", taken, raising=False)
    await driven.open_turn()
    await driven.runner._consume(api_error())
    await driven.runner.send("Try again")
    await driven.runner._consume(result(LIMIT, 429))
    assert [event["message"] for event in driven.events("error")] == [LIMIT, LIMIT]


async def test_a_turn_held_for_its_subagents_says_at_once_which_request_failed(
    driven: DrivenHarness,
) -> None:
    driven.subagent("agent-1", [transcript_row("tool_use")])
    await driven.open_turn()
    for message in (api_error(), result(LIMIT, 429)):
        await driven.runner._consume(message)
    assert driven.events("turn_completed") == []
    assert [event["message"] for event in driven.events("error")] == [LIMIT]
    await driven.runner._stop_hold()
