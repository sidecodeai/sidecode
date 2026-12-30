"""Whether a conversation waits for the person's next message, and what the model reads of it (A83).

Whether it waits is decided here, from the session's summary and from the end of its last round,
and never by the model. A round is the task board's (``board/window.py``), and so is how one is
rendered, with fewer lines (``lines.py``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial

from ..board.window import (
    Event,
    Round,
    display_order,
    is_person_message,
    newest,
    round_lines,
    seq_of,
    split_rounds,
    untrusted_ends,
)
from ..index import IndexedSession
from .limits import EARLIER_WORDS, LAST_WORDS, ROUNDS, WINDOW_MAX_CHARS
from .lines import told

#: The one state in which a message starts the agent's next turn. A session a terminal holds
#: (`readonly`) cannot be written to from an app, and one that is closed waits for nobody.
AT_REST = "idle"

#: The events that say something in a round: the last of them is what it ended with.
_SAYS = frozenset({"user_message", "assistant_text", "tool_call", "approval", "question", "error"})
_ASKS = frozenset({"approval", "question"})

_last_words = partial(untrusted_ends, head=LAST_WORDS[0], tail=LAST_WORDS[1])
_earlier_words = partial(untrusted_ends, head=EARLIER_WORDS[0], tail=EARLIER_WORDS[1])


@dataclass(frozen=True)
class Moment:
    """A conversation that waits for the person, as the model reads it."""

    conversation: str
    rounds: int
    #: What the person wrote last, which a suggestion must not repeat; empty when it was not read.
    last_message: str
    #: The last event of the conversation, a command the device answered itself left out.
    last_seq: int


def at_rest(indexed: IndexedSession) -> bool:
    """Whether the session's own summary says that nothing runs, waits or is queued."""
    queued = indexed.summary.get("queued")
    return indexed.state == AT_REST and not (isinstance(queued, int) and queued > 0)


def read_moment(events: Sequence[Event], *, reached_start: bool) -> Moment | None:
    """The newest rounds of a page of history, or ``None`` when they do not wait for the person."""
    ordered = display_order(events)
    rounds = split_rounds(ordered, reached_start=reached_start)[-ROUNDS:]
    if not rounds or not _answered(rounds[-1]):
        return None
    lines = [round_lines(item, report=_earlier_words, told=told) for item in rounds[:-1]]
    lines.append(round_lines(rounds[-1], report=_last_words, told=told))
    last = next((event for event in reversed(ordered) if is_person_message(event)), {})
    return Moment(
        conversation=newest(lines, WINDOW_MAX_CHARS),
        rounds=len(rounds),
        last_message=str(last.get("text") or ""),
        last_seq=max(map(seq_of, ordered)),
    )


def _answered(last: Round) -> bool:
    """Whether the round ended with the agent's own words, and with nothing left open."""
    says = [event for event in last.events if event.get("kind") in _SAYS]
    if not says or says[-1].get("kind") != "assistant_text" or says[-1].get("done") is not True:
        return False
    if any(event["kind"] in _ASKS and event.get("status") == "pending" for event in says):
        return False
    # A session that is only watched reports no end of a turn, and then its last words decide.
    ends = [event for event in last.events if event.get("kind") == "turn_completed"]
    return not ends or ends[-1].get("stop_reason") == "completed"
