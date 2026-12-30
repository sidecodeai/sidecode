"""The suggested replies as the gateway runs them: what an app's `suggestion.get` is answered (A83).

An answer can take a device's time and a model's, so every request is worked on in a task of its
own and the app's socket reads on. A socket has only so many of them waiting, and none once it is
closed (``waiting.py``). What the gateway knows itself comes first: whose session it is,
whether the account wants suggestions and may have them, whether the session waits for a message at
all, and the answer it holds for that state. Only then is one made (``runner.py``), once for
everybody who asks about the same state meanwhile.

Nothing of it outlives what it belongs to: a conversation that goes on, turning the preference off,
and removing the session, the device or the account forget the answers held and end the ones being
made.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Collection
from typing import Protocol

from ..board.admission import Admissions
from ..board.context import BoardHost, PreferenceLookup, SessionLookup, queue_hash
from ..board.history import Frame
from ..board.policy import BoardPolicy
from ..connections import AppConnection
from ..frames import (
    ERROR_BAD_REQUEST,
    ERROR_INTERNAL,
    ERROR_NOT_FOUND,
    error_reply,
    ok_reply,
    request_id,
    text_field,
)
from ..index import IndexedSession
from ..logging import logger
from .flights import Flights
from .held import HeldAnswers, Wanted
from .limits import CLOSING_SECONDS, REFUSAL_SECONDS
from .moment import at_rest
from .outcome import NOT_WAITING, OFF, RATE_LIMITED, Suggestion, without
from .runner import Runner
from .waiting import Waiting

log = logger("rc_gateway.suggestions")


class SuggestionHost(BoardHost, Protocol):
    session_listeners: list[Callable[[IndexedSession], None]]
    session_drop_listeners: list[Callable[[str], None]]


class SuggestionService:
    def __init__(
        self,
        host: SuggestionHost,
        sessions: SessionLookup,
        preferences: PreferenceLookup,
        policy: BoardPolicy,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        def now_ms() -> int:
            return int(clock() * 1000)

        self._host = host
        self._sessions = sessions
        self._preferences = preferences
        self._admissions = Admissions(
            policy, now_ms, refusal_seconds=REFUSAL_SECONDS, closing_seconds=CLOSING_SECONDS
        )
        self._held = HeldAnswers()
        self._flights = Flights()
        self._runner = Runner(host, preferences, self._admissions, self._held, now_ms)
        self._waiting = Waiting()

    # ---- lifecycle ----

    def start(self) -> None:
        self._host.session_listeners.append(self.on_session)
        self._host.session_drop_listeners.append(self.on_session_dropped)

    async def stop(self) -> None:
        self._host.session_listeners.remove(self.on_session)
        self._host.session_drop_listeners.remove(self.on_session_dropped)
        await self._waiting.stop()
        await self._flights.stop()
        await self._admissions.close()

    # ---- app requests ----

    async def handle_app_frame(self, connection: AppConnection, frame: Frame) -> None:
        """The hub's hook: answer a `suggestion.get` off the socket's read loop.

        One too many is refused on that loop, so refusals do not pile up either.
        """
        identifier = request_id(frame)
        if not identifier:
            log.debug("suggestion request without an id dropped")
            return
        if self._waiting.full(connection.id):
            await self._host.send_app(
                connection, ok_reply(identifier, without(RATE_LIMITED).view())
            )
            return
        session_id = text_field(frame, "session_id")
        self._waiting.begin(connection.id, self._reply(connection, identifier, session_id))

    def on_app_detached(self, connection: AppConnection) -> None:
        """The hub's hook: a socket closed. What was being made for it stays for the others."""
        self._waiting.end(connection.id)

    async def _reply(self, connection: AppConnection, identifier: str, session_id: str) -> None:
        try:
            reply = await self._answer(connection.username, identifier, session_id)
        except Exception:
            log.exception("suggestion request failed")
            reply = error_reply(identifier, ERROR_INTERNAL, "the gateway could not answer")
        await self._host.send_app(connection, reply)

    async def _answer(self, username: str, identifier: str, session_id: str) -> Frame:
        if not session_id:
            return error_reply(identifier, ERROR_BAD_REQUEST, "session_id is required")
        account = await self._host.session_account(session_id)
        # Another account's session is answered as one that does not exist (A24).
        if account is None or account[1] != username:
            return error_reply(identifier, ERROR_NOT_FOUND, "unknown session")
        suggestion = await self._suggest(session_id, account[0], username)
        return ok_reply(identifier, suggestion.view())

    async def _suggest(self, session_id: str, device_id: str, username: str) -> Suggestion:
        while True:
            refusal = await self._refusal(username)
            if refusal is not None:
                return without(refusal)
            indexed = await self._sessions.get(session_id)
            # Texts can be queued a moment before the session's summary counts them.
            queued = queue_hash(self._host.queue_snapshot(session_id))
            if indexed is None or queued or not at_rest(indexed):
                return without(NOT_WAITING)
            wanted = Wanted(session_id, device_id, username, indexed.last_seq)
            held = self._held.get(wanted)
            if held is not None:
                return held
            flight = self._flights.get(session_id)
            if flight is None:
                flight = self._flights.begin(wanted, self._runner.run(wanted))
            suggestion = await flight.answer()
            if flight.wanted == wanted:
                return suggestion
            # It was about an earlier state of the session: look again.

    async def _refusal(self, username: str) -> str | None:
        """Why the account gets no suggestion, from what the gateway holds itself, or ``None``."""
        if not (await self._preferences.get(username)).suggestions_on:
            return OFF
        return await self._admissions.quick(username)

    # ---- what takes an answer away ----

    def on_session(self, indexed: IndexedSession) -> None:
        """The hub's hook: a device reported a session. Memory only.

        One that is no longer at rest goes on, and nobody will be shown what was suggested before.
        Its number alone says nothing: it grows with a report the device gives itself, too.
        """
        if not at_rest(indexed):
            self.on_session_dropped(indexed.session_id)

    async def on_device_online(self, device_id: str, reported: Collection[str]) -> None:
        """The hub's hook: a device said hello and reported these sessions, which are indexed.

        They may have gone on while it was away. What was suggested stays for one that came back in
        the state it was made for, so a link that drops does not have it paid for again.
        """
        for session_id in self._held.of_device(device_id):
            indexed = await self._sessions.get(session_id) if session_id in reported else None
            same = indexed is not None and self._held.answers(session_id, indexed.last_seq)
            if indexed is None or not same or not at_rest(indexed):
                self._held.forget(session_id)

    def on_session_dropped(self, session_id: str) -> None:
        """The hub's hook: a session left the gateway. Memory only."""
        self._held.forget(session_id)
        self._flights.end(lambda wanted: wanted.session_id == session_id, NOT_WAITING)

    def forget_device(self, device_id: str) -> None:
        self._forget(lambda wanted: wanted.device_id == device_id, NOT_WAITING)
        self._runner.forget_device(device_id)

    def end_account(self, username: str) -> None:
        """The account turned its suggestions off, or was disabled."""
        self._forget(lambda wanted: wanted.username == username, OFF)

    def forget_account(self, username: str) -> None:
        """A deleted account leaves nothing to whoever has its name next."""
        self.end_account(username)
        self._runner.forget_account(username)
        self._admissions.forget(username)

    def _forget(self, matches: Callable[[Wanted], bool], reason: str) -> None:
        self._held.drop(matches)
        self._flights.end(matches, reason)
