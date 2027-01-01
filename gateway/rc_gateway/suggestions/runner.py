"""One suggestion, from the account's permission to the answer that is held (A83).

In order, stopping at the first step that says no: the account's permission; its calls of the last
minute; the policy, before the device is read; the device; the newest part of the session's history
(``reading.py``); whether that waits for the person at all; whether it is what the held answer was
made from. Only then is the model asked, and its answer held, "nothing to suggest" as well, and one
with nothing to read in it, which was paid for like any other. A call that failed is not held: the
next request tries again.

The wait for a device can last over a minute, and a plan may end in it. So what the gateway holds
of the policy itself is asked again when the wait is over, before the device is read, and once more
before anything is made of what was read. A call the model already has may finish.

The call is counted before the history is asked for, and not given back when none is made after
all, so the limit on calls holds for what a device has to read as well. Each device is read for two
at a time, and one that is slow or reconnects holds up no other.

Each one writes one log line, `suggestion run`, with ids and counts and never anything a person or
an agent wrote, nor the model's answer.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from ..board.admission import Admissions
from ..board.asking import while_allowed
from ..board.context import BoardHost, PreferenceLookup
from ..board.llm import BoardModel, Completion, ModelFailure, complete_within
from ..board.pacing import RecentCalls
from ..board.policy import BoardRefusal
from ..board.window import Event
from ..logging import logger
from .answer import InvalidAnswer, read_answer
from .held import HeldAnswers, Wanted
from .limits import (
    CALLS_PER_MINUTE,
    MINUTE_MS,
    MODEL_LEAST_SECONDS,
    MODEL_TIMEOUT_SECONDS,
    READS_PER_DEVICE,
    WHOLE_SECONDS,
)
from .moment import Moment, read_moment
from .outcome import (
    DEVICE_OFFLINE,
    HISTORY_UNAVAILABLE,
    MODEL_FAILED,
    NONE,
    NOT_WAITING,
    OFF,
    RATE_LIMITED,
    Suggestion,
    without,
)
from .prompt import messages
from .reading import read_newest

log = logger("rc_gateway.suggestions")

#: Outcomes of the log line alone: a text was suggested, the same state had its answer already, and
#: the model's answer was none a suggestion can be made of, which an app is told as `none`.
SUGGESTED = "suggested"
HELD = "held"
INVALID_OUTPUT = "invalid_output"


@dataclass
class _Record:
    """What one suggestion's log line says."""

    wanted: Wanted
    started: float
    outcome: str = ""
    events: int = 0
    rounds: int = 0
    window_chars: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None

    def write(self) -> None:
        fields: dict[str, object] = {
            "session_id": self.wanted.session_id,
            "device_id": self.wanted.device_id,
            "username": self.wanted.username,
            "outcome": self.outcome,
            "events": self.events,
            "rounds": self.rounds,
            "window_chars": self.window_chars,
        }
        if self.input_tokens is not None:
            fields["input_tokens"] = self.input_tokens
        if self.output_tokens is not None:
            fields["output_tokens"] = self.output_tokens
        fields["ms"] = int((time.monotonic() - self.started) * 1000)
        log.info("suggestion run", **fields)


class _Stop(Exception):
    """No suggestion, for ``reason``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Runner:
    def __init__(
        self,
        host: BoardHost,
        preferences: PreferenceLookup,
        admissions: Admissions,
        held: HeldAnswers,
        now_ms: Callable[[], int],
    ) -> None:
        self._host = host
        self._preferences = preferences
        self._admissions = admissions
        self._held = held
        self._now_ms = now_ms
        self._calls = RecentCalls(CALLS_PER_MINUTE, MINUTE_MS)
        #: Whose histories are being read, by account and device.
        self._reads: dict[tuple[str, str], asyncio.Semaphore] = {}

    def forget_account(self, username: str) -> None:
        self._calls.forget(username)
        self._reads = {of: reads for of, reads in self._reads.items() if of[0] != username}

    def forget_device(self, device_id: str) -> None:
        self._reads = {of: reads for of, reads in self._reads.items() if of[1] != device_id}

    async def run(self, wanted: Wanted) -> Suggestion:
        """The suggestion for one state of a session, or why there is none; it never fails."""
        record = _Record(wanted, started=time.monotonic())
        try:
            suggestion = await self._suggest(wanted, record)
        except _Stop as stop:
            record.outcome = stop.reason
            suggestion = without(stop.reason)
        except BoardRefusal as refusal:
            record.outcome = f"refused:{refusal.reason}"
            suggestion = without(refusal.reason)
        except ModelFailure:
            record.outcome = MODEL_FAILED
            suggestion = without(MODEL_FAILED)
        except Exception:
            log.exception("suggestion failed", session_id=wanted.session_id)
            record.outcome = MODEL_FAILED
            suggestion = without(MODEL_FAILED)
        record.write()
        return suggestion

    async def _suggest(self, wanted: Wanted, record: _Record) -> Suggestion:
        if not (await self._preferences.get(wanted.username)).suggestions_on:
            raise _Stop(OFF)
        self._check_calls(wanted.username)
        model = await self._admissions.admit(wanted.username)
        events, reached_start = await self._read(wanted)
        await self._admissions.recheck(wanted.username)
        record.events = len(events)
        moment = read_moment(events, reached_start=reached_start)
        if moment is None:
            raise _Stop(NOT_WAITING)
        record.rounds = moment.rounds
        record.window_chars = len(moment.conversation)
        held = self._held.same(wanted, moment.last_seq)
        if held is not None:
            record.outcome = HELD
            return held
        suggestion = await self._made(wanted, model, moment, record)
        self._held.put(wanted, moment.last_seq, suggestion)
        return suggestion

    async def _made(
        self, wanted: Wanted, model: BoardModel, moment: Moment, record: _Record
    ) -> Suggestion:
        """What the model's answer comes to; a call that failed is raised."""
        try:
            seconds = model_seconds(time.monotonic() - record.started)
            completion = await self._ask(wanted.username, model, moment, seconds)
        except ModelFailure as failure:
            if not failure.answered:
                raise
            record.outcome = INVALID_OUTPUT
            return without(NONE)
        record.input_tokens = completion.input_tokens
        record.output_tokens = completion.output_tokens
        return _read(completion, moment, record)

    def _check_calls(self, username: str) -> None:
        if self._calls.retry_at(username, self._now_ms()) is not None:
            raise _Stop(RATE_LIMITED)

    async def _read(self, wanted: Wanted) -> tuple[list[Event], bool]:
        """The session's newest events, and whether they go back to its start."""
        device_id, username = wanted.device_id, wanted.username
        if not self._host.device_online(device_id):
            raise _Stop(DEVICE_OFFLINE)
        # Other sessions of the account may have called since the first look.
        self._check_calls(username)
        self._calls.record(username, self._now_ms())
        reads = self._reads.setdefault((username, device_id), asyncio.Semaphore(READS_PER_DEVICE))
        async with reads:
            newest = await read_newest(
                while_allowed(self._host, partial(self._admissions.recheck, username)),
                device_id,
                wanted.session_id,
            )
        if newest is None:
            online = self._host.device_online(device_id)
            raise _Stop(HISTORY_UNAVAILABLE if online else DEVICE_OFFLINE)
        return newest

    async def _ask(
        self, username: str, model: BoardModel, moment: Moment, seconds: float
    ) -> Completion:
        try:
            return await complete_within(
                seconds, model, messages(moment.conversation), feature="suggestion"
            )
        except BoardRefusal as refusal:
            self._admissions.refuse(username, refusal)
            raise


def model_seconds(spent: float) -> float:
    """The seconds the model has when a suggestion already took ``spent``."""
    return min(MODEL_TIMEOUT_SECONDS, max(MODEL_LEAST_SECONDS, WHOLE_SECONDS - spent))


def _read(completion: Completion, moment: Moment, record: _Record) -> Suggestion:
    try:
        text = read_answer(completion.text, last_message=moment.last_message)
    except InvalidAnswer:
        record.outcome = INVALID_OUTPUT
        return without(NONE)
    record.outcome = NONE if text is None else SUGGESTED
    return without(NONE) if text is None else Suggestion(text)
