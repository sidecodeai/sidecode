"""A83: an answer is held for the state it was made in, and only so many are."""

from __future__ import annotations

from dataclasses import replace

from rc_gateway.suggestions.held import HeldAnswers, Wanted
from rc_gateway.suggestions.outcome import Suggestion

WANTED = Wanted("s1", "d1", "ada", last_seq=7)
YES = Suggestion("Yes")


def test_an_answer_is_good_from_the_number_asked_about_to_the_last_event_read() -> None:
    held = HeldAnswers()
    held.put(WANTED, 9, YES)
    good = [seq for seq in range(5, 12) if held.get(replace(WANTED, last_seq=seq)) is not None]
    assert good == [7, 8, 9]


def test_a_history_that_ends_behind_the_index_answers_for_the_indexs_number() -> None:
    held = HeldAnswers()
    held.put(WANTED, 5, YES)
    assert held.get(WANTED) == YES
    assert held.get(replace(WANTED, last_seq=8)) is None


def test_a_number_that_went_on_over_the_same_history_is_the_same_state() -> None:
    held = HeldAnswers()
    held.put(WANTED, 7, YES)
    later = replace(WANTED, last_seq=8)
    assert held.same(later, 9) is None
    assert held.same(later, 7) == YES
    assert held.get(later) == YES


def test_the_one_longest_unasked_goes_first() -> None:
    held = HeldAnswers(limit=2)
    first, second, third = (replace(WANTED, session_id=name) for name in ("a", "b", "c"))
    held.put(first, 7, YES)
    held.put(second, 7, YES)
    assert held.get(first) == YES
    held.put(third, 7, YES)
    assert held.get(second) is None and len(held) == 2
    assert held.get(first) == YES and held.get(third) == YES
