"""Stand-ins for the suggested replies' surroundings: the task board's (``board/fakes.py``), with
the listeners the hub has and the preference this feature reads."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from rc_gateway.board.policy import BoardPolicy, OperatorPolicy
from rc_gateway.connections import AppConnection
from rc_gateway.index import IndexedSession
from rc_gateway.preference_store import Preferences
from rc_gateway.suggestions.service import SuggestionService

from ..board.fakes import (
    DEVICE,
    OWNER,
    SESSION,
    START,
    Event,
    FakeHost,
    FakeModel,
    FakePreferences,
    FakeSessions,
    Frame,
    person,
    reply,
    until,
)
from ..conftest import VirtualClock, fake_app

TEXT = "Yes, run the full suite"
OTHER_DEVICE = "0d0d0d0d-0000-4000-8000-000000000002"


def answer(text: str | None = TEXT) -> str:
    """A model's answer."""
    return json.dumps({"reply": text}, ensure_ascii=False)


def waiting(last_seq: int = 2, asked: str = "Fixed. Should I run the full suite?") -> list[Event]:
    """A conversation whose agent has finished and asks something, up to ``last_seq``."""
    return [person(last_seq - 1, "Fix the flaky test"), reply(last_seq, asked)]


class SuggestionHost(FakeHost):
    def __init__(self) -> None:
        super().__init__()
        self.session_drop_listeners: list[Callable[[str], None]] = []
        self.session_listeners: list[Callable[[IndexedSession], None]] = []


class SuggestionPreferences(FakePreferences):
    def turn(self, on: bool, username: str = OWNER) -> Preferences:
        self.values[username] = Preferences(suggestions=on)
        return self.values[username]


@dataclass
class Rig:
    service: SuggestionService
    host: SuggestionHost
    sessions: FakeSessions
    preferences: SuggestionPreferences
    model: FakeModel
    clock: VirtualClock

    async def ask(self, connection: AppConnection, session_id: str = SESSION) -> str:
        """Send one `suggestion.get`, and return its id."""
        identifier = str(uuid.uuid4())
        await self.service.handle_app_frame(
            connection, {"type": "suggestion.get", "id": identifier, "session_id": session_id}
        )
        return identifier

    async def answered(self, connection: AppConnection, identifier: str) -> Frame:
        def replies() -> list[Frame]:
            return [item for item in self.host.replies(connection) if item["id"] == identifier]

        await until(lambda: bool(replies()))
        (frame,) = replies()
        return frame

    async def get(self, session_id: str = SESSION, username: str = OWNER) -> Frame:
        """The result of one `suggestion.get` that is not refused."""
        connection = fake_app(username)
        frame = await self.answered(connection, await self.ask(connection, session_id))
        assert frame["ok"] is True, frame
        result: Frame = frame["result"]
        return result

    def reports(self, state: str, last_seq: int, session_id: str = SESSION) -> None:
        """The device reports the session: the index first, then the listeners, as the hub does."""
        indexed = self.sessions.put(session_id, state=state, last_seq=last_seq)
        for listener in self.host.session_listeners:
            listener(indexed)

    def goes_on(self, last_seq: int, session_id: str = SESSION) -> None:
        """The session had another round, which waits as well."""
        self.host.history.setdefault(session_id, []).extend(waiting(last_seq))
        self.sessions.put(session_id, last_seq=last_seq)

    def also(self, session_id: str, *, username: str = OWNER, device: str = DEVICE) -> str:
        """One more session that waits."""
        self.host.own(session_id, username, device)
        self.host.online.add(device)
        self.host.history[session_id] = waiting()
        self.sessions.put(session_id, last_seq=2, device=device)
        return session_id


def make_rig(*, on: bool = True, policy: Callable[[FakeModel], BoardPolicy] | None = None) -> Rig:
    """The service with one session that waits, whose model suggests ``TEXT`` until told else."""
    clock = VirtualClock()
    clock.now = START
    host, sessions, preferences = SuggestionHost(), FakeSessions(), SuggestionPreferences()
    model = Suggesting()
    preferences.turn(on)
    service = SuggestionService(
        host,
        sessions,
        preferences,
        policy(model) if policy is not None else OperatorPolicy(model),
        clock=lambda: clock.now,
    )
    service.start()
    rig = Rig(service, host, sessions, preferences, model, clock)
    rig.also(SESSION)
    return rig


class Suggesting(FakeModel):
    """Suggests ``TEXT`` once its script runs out."""

    otherwise = answer()
