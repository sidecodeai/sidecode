"""A83: the model's answer is one short line the person could have typed, or it is no suggestion."""

from __future__ import annotations

import json

import pytest

from rc_gateway.suggestions.answer import InvalidAnswer, read_answer
from rc_gateway.suggestions.limits import TEXT_CHARS

from .fakes import answer


def test_a_reply_is_taken_as_it_is_without_the_space_around_it() -> None:
    assert read_answer(answer("  Yes, commit it \n"), last_message="Fix it") == "Yes, commit it"
    assert read_answer(answer("提交吧"), last_message="改完就提交") == "提交吧"


def test_fences_and_prose_around_the_object_are_set_aside() -> None:
    raw = 'Here you are:\n```json\n{"reply": "Option 1"}\n```'
    assert read_answer(raw, last_message="") == "Option 1"


@pytest.mark.parametrize("raw", [answer(None), answer(""), answer("  ")])
def test_no_reply_is_no_suggestion(raw: str) -> None:
    assert read_answer(raw, last_message="") is None


def test_the_longest_reply_the_contract_allows() -> None:
    longest = "x" * TEXT_CHARS
    assert read_answer(answer(longest), last_message="") == longest
    with pytest.raises(InvalidAnswer):
        read_answer(answer(longest + "x"), last_message="")


@pytest.mark.parametrize(
    "raw",
    [
        "Yes, commit it",
        "",
        "{}",
        '["Yes"]',
        '{"reply": 1}',
        '{"reply": ["Yes"]}',
        '{"reply": "Yes',
        answer("/clear"),
        answer("  /compact now"),
        answer("Yes.\nAnd push it"),
        answer("Yes\x07"),
        answer("Yes" + chr(0x202E) + "on"),
        '{"reply": "Yes \\ud83d"}',
    ],
)
def test_anything_else_is_refused(raw: str) -> None:
    with pytest.raises(InvalidAnswer):
        read_answer(raw, last_message="")


@pytest.mark.parametrize("sign", ["/", "!", "#", "@", "&"])
def test_nothing_begins_with_what_an_agents_prompt_takes_for_itself(sign: str) -> None:
    for text in (f"{sign}rm -rf build", f"  {sign} build", sign):
        with pytest.raises(InvalidAnswer):
            read_answer(answer(text), last_message="")
    # Within the reply it is a character like any other.
    text = f"Yes, take {sign}2"
    assert read_answer(answer(text), last_message="") == text


@pytest.mark.parametrize("last", ["Run the tests", "run the tests!", "  Run  the tests. "])
def test_what_the_person_said_last_is_not_suggested_again(last: str) -> None:
    with pytest.raises(InvalidAnswer):
        read_answer(answer("Run the tests"), last_message=last)
    assert read_answer(answer("Run the tests again"), last_message=last) is not None


def test_a_message_of_signs_alone_is_compared_as_it_is() -> None:
    with pytest.raises(InvalidAnswer):
        read_answer(json.dumps({"reply": "+1"}), last_message="1")
    assert read_answer(json.dumps({"reply": "??"}), last_message="!!") == "??"
