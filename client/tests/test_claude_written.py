"""What Claude Code was handed and has not taken yet, and whether it is at work (A84).

The rows are those of Claude Code 2.1.291 and 2.1.358, which say the same.
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from claude_agent_sdk import SystemMessage

from rc_client.agents.claude.at_work import AtWork, said_state
from rc_client.agents.claude.written import Prompt, Written

BLOCKED = "UserPromptSubmit operation blocked by hook:\nno secrets here"


def waiting(*texts: str) -> tuple[Written, list[Prompt]]:
    written = Written()
    prompts = [Prompt(text, [], {"text": text}) for text in texts]
    for prompt in prompts:
        written.add(prompt)
    return written, prompts


def refusal(words: str) -> str:
    return f"{BLOCKED}\n\nOriginal prompt: {words}"


async def test_a_prompt_is_written_with_a_name_of_its_own() -> None:
    first, second = Prompt("one", [], None), Prompt("one", [], None)

    rows = [row async for row in first.row()]

    assert rows == [
        {
            "type": "user",
            "message": {"role": "user", "content": "one"},
            "parent_tool_use_id": None,
            "uuid": first.uuid,
        }
    ]
    assert first.uuid != second.uuid


def test_a_row_claims_the_prompt_it_names_and_no_other() -> None:
    written, (first, second) = waiting("one", "two")

    assert written.claim(second.uuid) is second
    assert written.claim(second.uuid) is None
    assert written.claim("a tool's result") is None
    assert written.claim(None) is None
    assert list(written) == [first]


def asked(answer: Callable[[dict[str, Any]], dict[str, Any]]) -> Any:
    """A client whose CLI gives this answer to a control request."""

    class Query:
        async def _send_control_request(
            self, request: dict[str, Any], timeout: float = 60.0
        ) -> dict[str, Any]:
            return answer(request)

    return SimpleNamespace(_query=Query())


async def test_all_are_dropped_where_claude_says_so_of_each() -> None:
    written, (first, second) = waiting("one", "two")
    dropped = [first.uuid, second.uuid]
    client = asked(lambda request: {"cancelled": request["message_uuid"] in dropped})

    assert await written.recall(client)
    dropped.remove(first.uuid)
    assert not await written.recall(client), "it is at that one already"
    assert not await written.recall(asked(lambda _: {})), "nor does it know the request"


async def test_all_wait_on_where_a_stopped_claude_names_each() -> None:
    written, (first, second) = waiting("one", "two")
    queued = [second.uuid, first.uuid]
    client = asked(lambda _: {"still_queued": queued})

    assert await written.interrupt(client)
    queued.remove(first.uuid)
    assert not await written.interrupt(client), "the Stop was for that one"
    assert not await written.interrupt(asked(lambda _: {})), "an answer that names none"


async def test_one_that_is_taken_as_claude_is_stopped_has_not_waited_on() -> None:
    written, (first,) = waiting("one")

    def takes_it(request: dict[str, Any]) -> dict[str, Any]:
        written.claim(first.uuid)
        return {"still_queued": []}

    assert not await written.interrupt(asked(takes_it))


def test_a_turn_waits_only_for_what_it_is_to_answer() -> None:
    written, (first,) = waiting("one")
    written.await_all()
    second = Prompt("two", [], None)
    written.add(second)

    assert written.awaited
    written.claim(first.uuid)

    assert written and not written.awaited


def test_a_prompt_that_nobody_will_take_is_forgotten_once() -> None:
    written, (first, second) = waiting("one", "two")

    assert [prompt for prompt in written if written.take_back(prompt)] == [first, second]
    assert not written.take_back(first)
    assert not written


@pytest.mark.parametrize(
    ("line", "text"),
    [
        (refusal("two"), "two"),
        # The hook saw two of them as one, and the CLI names the last.
        (refusal("one\ntwo"), "two"),
        (refusal("one\nof two\nlines"), "of two\nlines"),
    ],
)
def test_a_refused_prompt_is_found_by_its_words(line: str, text: str) -> None:
    written, _ = waiting("one", "two", "of two\nlines", "lines")

    found = written.refused(line)

    assert found is not None
    prompt, reason = found
    assert (prompt.text, reason) == (text, BLOCKED)


@pytest.mark.parametrize("line", ["", "one", BLOCKED, refusal("three"), refusal("someone")])
def test_any_other_line_refuses_nothing(line: str) -> None:
    written, (first,) = waiting("one")

    assert written.refused(line) is None
    assert list(written) == [first]


def test_a_turn_that_names_nothing_was_for_the_oldest_it_found() -> None:
    """A command that only a terminal has gets an answer, and no row that says it was taken."""
    written, (first,) = waiting("/help")
    written.turn_begins()
    written.add(Prompt("sent since", [], None))

    assert written.passed_over() is first
    assert written.passed_over() is None


def test_a_turn_that_names_a_prompt_passes_over_none() -> None:
    written, (first, _) = waiting("one", "two")
    written.turn_begins()
    written.claim(first.uuid)

    assert written.passed_over() is None
    written.turn_begins()
    assert written.passed_over() is not None


def test_a_refusal_names_a_prompt_too() -> None:
    written, _ = waiting("one", "two")
    written.turn_begins()

    assert written.refused(refusal("one")) is not None
    assert written.passed_over() is None


def test_only_a_command_can_be_read_before_it_is_named() -> None:
    written, prompts = waiting("/compact", "one")
    assert [prompt.maybe_read for prompt in prompts] == [False, False]

    written.turn_begins()

    assert [prompt.maybe_read for prompt in prompts] == [True, False]


def system(subtype: str, **data: Any) -> SystemMessage:
    return SystemMessage(subtype=subtype, data={"type": "system", "subtype": subtype, **data})


def test_only_a_state_row_says_a_state() -> None:
    assert said_state(system("session_state_changed", state="idle")) == "idle"
    assert said_state(system("init", state="idle")) is None


def test_a_turn_of_claudes_is_its_own_until_it_takes_a_prompt() -> None:
    work = AtWork()
    turns = [work.turn]

    for step in (work.begins, work.takes_prompt, work.ends):
        step()
        turns.append(work.turn)

    assert turns == [None, "agent", "remote", None]


def test_a_prompt_that_comes_before_its_turn_makes_the_turn_ours() -> None:
    """With several waiting, all but the last are named before `init`."""
    work = AtWork()

    work.takes_prompt()
    work.begins()

    assert work.turn == "remote"


def test_claude_rests_from_its_word_until_the_next_sign_of_work() -> None:
    work = AtWork()
    work.begins()
    work.ends()
    assert not work.rested.is_set()

    signs: list[Callable[[], None]] = [
        lambda: work.says("running"),
        work.begins,
        work.takes_prompt,
    ]
    for sign in signs:
        work.says("idle")
        assert work.rested.is_set()
        sign()
        assert not work.rested.is_set()


def test_an_idle_claude_is_at_no_turn() -> None:
    work = AtWork()
    work.begins()

    work.says("idle")

    assert work.turn is None
