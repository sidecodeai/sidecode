"""What one session is doing, read from its events in order (A73, PROTOCOL §4.4).

A turn is under way from `turn_started` to `turn_completed`. A terminal session the device only
watches has neither (A7): there `status` says when it starts and stops working, its rows arrive a
moment before that, and an outage's events are fetched without it. So the end of a turn is read from
whatever says so first, a second word on the same end adds nothing, and what the agent says between
two turns counts for the one that is about to begin.

Nothing says that a turn of such a session failed either: it did if an error is the last word on it.
One that fails at once is often over before the device looks at its file again, and then not even a
`status` tells of it, only what was asked and the error.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass, replace

from ..frames import Frame, int_field, object_field, text_field
from .model import ASK, FAILED, LIMIT, REPLY, STEP, THINK, WRITE, Activity
from .wording import plain_text, reply_text, step_text

TOOL_KINDS = frozenset(
    {"shell", "read", "edit", "write", "search", "web", "mcp", "subagent", "todo", "other"}
)
#: The states of a session with no turn under way and nothing wrong (§4.5).
RESTING_STATES = frozenset({"idle", "readonly", "stopped"})
#: The memory for all the calls and requests a session has open. Seventeen fit with the words they
#: usually have and seven with the longest, which keeps a full table below 200 MiB, whatever devices
#: send.
MAX_OPEN_BYTES = 6_500
#: What one of them takes besides its words.
OPEN_BYTES = 290


@dataclass(frozen=True, slots=True)
class _Open:
    """A call that runs or a request that waits.

    Its words, and the id it is kept under, are kept as their hashes: all that is asked of them is
    whether they are the same, and a device decides how long they are.
    """

    words: int
    line: Activity

    @property
    def size(self) -> int:
        return OPEN_BYTES + sys.getsizeof(self.line.text)


class SessionReader:
    """One session's line. ``apply`` reads the next event and says whether the line changed."""

    def __init__(self, seq: int = 0) -> None:
        #: How far the session has been read: an event at or before it changes nothing.
        self.seq = seq
        self.activity: Activity | None = None
        #: True inside a turn and False after one. None when nobody can say: a turn may have begun
        #: before the first event read here, or something runs that no turn announced.
        self._working: bool | None = None
        #: Whether `turn_started` was read for the turn under way, and the time of the last one.
        self._announced = False
        self._began_at = 0
        #: Whether the last turn began with no `turn_started`, so that nothing announces its end.
        #: One that began before the first event read here may have. If it did not, its end says so.
        self._unannounced = True
        self._ended_seq = 0
        self._clock = 0
        self._outcome: Activity | None = None
        self._writing: Activity | None = None
        self._tools: dict[int, _Open] = {}
        self._approvals: dict[int, _Open] = {}
        self._questions: dict[int, _Open] = {}
        self._reply = ""
        self._error = ""

    def apply(self, event: Frame) -> bool:
        seq = int_field(event, "seq")
        if seq is None or seq <= self.seq:
            return False
        self.seq = seq
        if not tells(event):
            return False
        self._clock = int_field(event, "ts") or self._clock
        kind = text_field(event, "kind")
        if kind in _NOTES:
            _NOTES[kind](self, event)
            return False
        _READS[kind](self, event, self._clock)
        return self._settle(self._clock)

    def rest(self) -> bool:
        """The device says no turn is under way, whatever the events said."""
        self._come_to_rest(self._clock)
        return self._settle(self._clock)

    # ---- one method for each kind of event that tells something ----

    def _turn_started(self, event: Frame, at: int) -> None:
        if self._announced:
            # The turn before never ended, so what is left of it is not this one's.
            self._forget_turn()
        self._announced = self._working = True
        self._unannounced = False
        self._began_at = at

    def _turn_completed(self, event: Frame, at: int) -> None:
        self._unannounced = False
        limit = object_field(event, "limit")
        if limit is not None:
            self._end(Activity(LIMIT, at, resets_at=int_field(limit, "resets_at")))
        elif text_field(event, "stop_reason") == "error":
            self._fail(at, self._error)
        else:
            self._end_quietly(at)
            self._error = ""

    def _status(self, event: Frame, at: int) -> None:
        state = text_field(event, "state")
        if state == "running":
            self._working = True
            self._unannounced = not self._announced
        elif state in RESTING_STATES:
            self._come_to_rest(at)
        elif state == "error":
            self._fail(at, self._error or plain_text(text_field(event, "detail")))

    def _thinking(self, event: Frame, at: int) -> None:
        if event.get("done") is True or self._under_way(event):
            self._writing = None

    def _assistant_text(self, event: Frame, at: int) -> None:
        if event.get("done") is not True:
            if self._under_way(event) and self._writing is None:
                self._writing = Activity(WRITE, at)
            return
        self._writing = None
        said = reply_text(text_field(event, "text"))
        if said:
            self._reply = said
            self._go_on()
        if said and self._working is False:
            self._outcome = Activity(REPLY, at, text=said)

    def _tool_call(self, event: Frame, at: int) -> None:
        call = _identity(event, "block_id")
        if text_field(event, "status") != "running":
            self._tools.pop(call, None)
            return
        if not call or not self._under_way(event):
            return
        if call not in self._tools:
            self._writing = None
            self._go_on()
        tool_kind, title = _tool_kind(event), text_field(event, "title")
        purpose = _purpose(event) if tool_kind == "shell" else ""
        started = max(int_field(event, "started_at") or at, 0)

        def line() -> Activity:
            described = plain_text(purpose)
            text = described or step_text(tool_kind, title)
            return Activity(STEP, started, tool_kind, text, described=bool(described))

        self._note(self._tools, call, (tool_kind, title, purpose), line)

    def _approval(self, event: Frame, at: int) -> None:
        tool_kind, title = _tool_kind(event), text_field(event, "title")
        reason = text_field(event, "reason")

        def line() -> Activity:
            text = plain_text(reason) or step_text(tool_kind, title)
            return Activity(ASK, at, tool_kind=tool_kind, text=text)

        self._ask(self._approvals, event, (tool_kind, reason or title), line)

    def _question(self, event: Frame, at: int) -> None:
        questions = event.get("questions")
        first = questions[0] if isinstance(questions, list) and questions else None
        prompt = text_field(first, "prompt") if isinstance(first, dict) else ""
        self._ask(
            self._questions,
            event,
            ("", prompt),
            lambda: Activity(ASK, at, text=plain_text(prompt)),
        )

    # ---- what shows nothing by itself, and tells how to read what follows ----

    def _note_prompt(self, event: Frame) -> None:
        self._go_on()
        self._unannounced = not self._announced

    def _note_error(self, event: Frame) -> None:
        """Why the turn that is about to end failed, if it does."""
        # An error that names a block is that block's, a message that was not delivered say (§5.14).
        if not event.get("block_id"):
            self._error = plain_text(text_field(event, "message")) or self._error

    # ---- what is open, and how much of it is kept ----

    def _ask(
        self,
        waiting: dict[int, _Open],
        event: Frame,
        said: tuple[str, ...],
        line: Callable[[], Activity],
    ) -> None:
        request = _identity(event, "request_id") or _identity(event, "block_id")
        if text_field(event, "status") != "pending":
            waiting.pop(request, None)
        elif request:
            self._note(waiting, request, said, line)

    def _note(
        self,
        entries: dict[int, _Open],
        identity: int,
        said: tuple[str, ...],
        line: Callable[[], Activity],
    ) -> None:
        """Note a call or a request as open. One that is reported again keeps its place and time.

        A running call is reported again with every piece of its output, so the line is only made
        when its words are new.
        """
        held = entries.get(identity)
        words = hash(said)
        if held is not None and held.words == words:
            return
        made = line()
        if held is not None:
            made = replace(made, at=held.line.at)
        entries[identity] = _Open(words, made)
        self._make_room()

    def _make_room(self) -> None:
        """Let go of what would be shown last: the oldest call, then the newest request."""
        kinds = (self._tools, self._approvals, self._questions)
        while sum(entry.size for entries in kinds for entry in entries.values()) > MAX_OPEN_BYTES:
            if self._tools:
                del self._tools[next(iter(self._tools))]
            else:
                (self._questions or self._approvals).popitem()

    # ---- a turn, from its first sign to its end ----

    def _under_way(self, event: Frame) -> bool:
        """Whether something that runs or streams shows the agent at work.

        It does, turn or no turn, unless it started before the last turn ended: then it is a
        straggler of that turn and starts nothing.
        """
        if self._working is False:
            if (int_field(event, "first_seq") or self.seq) <= self._ended_seq:
                return False
            self._working = None
        return True

    def _go_on(self) -> None:
        """Whatever failed before this was not the last word on a turn nobody announces."""
        if self._unannounced:
            self._error = ""

    def _come_to_rest(self, at: int) -> None:
        """No turn is under way any more, which says how it ended only if nothing else will."""
        if not self._unannounced or not self._error:
            self._end_quietly(at)
        elif self._working is False:
            # Nothing showed it at work, so whatever is still asked did not end with it.
            self._outcome = Activity(FAILED, at, text=self._error)
            self._reply = self._error = ""
        else:
            self._fail(at, self._error)

    def _end_quietly(self, at: int) -> None:
        """The turn ended with nothing wrong, and what was last said in it is its outcome.

        Its error is kept: a `status` may come before the `turn_completed` that calls it failed.
        """
        if self._working is False:
            return
        error = self._error
        self._end(Activity(REPLY, at, text=self._reply) if self._reply else None)
        self._error = error

    def _fail(self, at: int, text: str) -> None:
        told = self._outcome
        if self._working is False and not text and told is not None and told.kind == FAILED:
            return
        self._end(Activity(FAILED, at, text=text))

    def _end(self, outcome: Activity | None) -> None:
        self._forget_turn()
        self._announced = self._working = False
        self._ended_seq = self.seq
        self._outcome = outcome

    def _forget_turn(self) -> None:
        self._writing = None
        self._tools.clear()
        self._approvals.clear()
        self._questions.clear()
        self._reply = self._error = ""

    # ---- the line ----

    def _settle(self, at: int) -> bool:
        if self._working is not False:
            # Another turn has begun, and how the last one ended is not told again.
            self._outcome = None
        before = self.activity
        self.activity = self._line(at)
        return self.activity != before

    def _line(self, at: int) -> Activity | None:
        for waiting in (self._approvals, self._questions):
            if waiting:
                return next(iter(waiting.values())).line
        if self._working is False:
            return self._outcome
        if self._writing is not None:
            return self._writing
        if self._tools:
            return next(reversed(self._tools.values())).line
        now = self.activity
        if now is not None and now.kind == THINK and now.at >= self._began_at:
            return now
        return Activity(THINK, at)


_READS: dict[str, Callable[[SessionReader, Frame, int], None]] = {
    "turn_started": SessionReader._turn_started,
    "turn_completed": SessionReader._turn_completed,
    "status": SessionReader._status,
    "thinking": SessionReader._thinking,
    "assistant_text": SessionReader._assistant_text,
    "tool_call": SessionReader._tool_call,
    "approval": SessionReader._approval,
    "question": SessionReader._question,
}

_NOTES: dict[str, Callable[[SessionReader, Frame], None]] = {
    "user_message": SessionReader._note_prompt,
    "error": SessionReader._note_error,
}


def tells(event: Frame) -> bool:
    """Whether an event can say anything about what its session is doing.

    A sub-agent's does not (`parent_block_id`): the call that started it is the step.
    """
    kind = text_field(event, "kind")
    return (kind in _READS or kind in _NOTES) and not event.get("parent_block_id")


def _tool_kind(event: Frame) -> str:
    kind = text_field(event, "tool_kind")
    # The one string for all of a kind, since every open call holds it.
    return sys.intern(kind) if kind in TOOL_KINDS else "other"


def _purpose(event: Frame) -> str:
    """What the agent wrote a command is for. Not every agent does."""
    return text_field(object_field(event, "input") or {}, "description")


def _identity(event: Frame, name: str) -> int:
    """What a call or a request is kept under. 0, which is the hash of no text, for none."""
    return hash(text_field(event, name))
