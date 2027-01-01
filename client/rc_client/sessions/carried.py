"""The record a client that stops leaves for the one that starts next (amendment A86).

An update restarts the client. A coding agent in a process of its own goes on meanwhile: Claude Code
in a terminal the client is attached to, and Codex on the shared app-server. What the client knows
of such a session is in its memory alone: the turn under way, the cards that wait for the person,
the messages held for it and those on their way to it. The client writes that down as it stops, and
the next one takes it up before it says anything (`carry_over.py`), so that no turn ends, no card
expires and no message is lost because of an update.

The record is one row of the registry, read once and deleted as it is read. What it says of an
agent's work is believed for `FRESH_FOR`. The messages in Up next are the person's, and come back
however old it is.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from typing import Any

from ..jsontext import as_object
from ..logging_setup import logger
from ..registry import Registry

log = logger("rc_client.carried")

KEY = "carried-over"
# How far the history of each session in the record went when its client was done.
HISTORY = "carried-over.history"
# How long after the stop a record still tells what an agent is doing. A restart takes seconds; what
# is older has been overtaken by a machine that slept or a client that stayed off.
FRESH_FOR = 600.0


@dataclass(slots=True)
class Carried:
    """What the last client left of a session whose agent's process went on without it.

    `runner` is what its runner said of itself (`agents.base.Outlives.carried`), and `away` how many
    seconds no client ran. The hub has put back the rest: the state, the turn and the queue.
    """

    runner: dict[str, Any]
    away: float


@dataclass(frozen=True, slots=True)
class Clock:
    """Both clocks at one moment, to carry times of the monotonic one over to another process.

    Most of those times measure how long something may take to show, and nothing can show while no
    client runs: of them the age is kept, as if the clock had stood still meanwhile. The others say
    when something happened, and keep that.
    """

    wall: float = field(default_factory=time.time)
    mono: float = field(default_factory=time.monotonic)

    def age(self, moment: float | None) -> float | None:
        return None if moment is None else self.mono - moment

    def aged(self, age: float | None) -> float | None:
        return None if age is None else self.mono - age

    def wall_at(self, moment: float | None) -> float | None:
        return None if moment is None else self.wall - (self.mono - moment)

    def mono_at(self, wall: float | None) -> float | None:
        return None if wall is None else self.mono - (self.wall - wall)


def built[T](kind: type[T], packed: dict[str, Any]) -> T:
    """A dataclass from its packed fields, without those this version of it does not have."""
    known = {each.name for each in fields(kind) if each.init}  # type: ignore[arg-type]
    return kind(**{name: value for name, value in packed.items() if name in known})


@dataclass(slots=True)
class Record:
    """What was written down: by session, and how long ago the client stopped."""

    sessions: dict[str, dict[str, Any]]
    away: float

    @property
    def fresh(self) -> bool:
        return self.away <= FRESH_FOR


def write(registry: Registry, sessions: dict[str, str], clock: Clock) -> None:
    """Store the record, on disk when this returns: the process may be killed a moment later.

    Each session is a JSON text of its own, so one that cannot be read spoils no other.
    """
    registry.put_back_kv(HISTORY, None)
    registry.set_kv(KEY, json.dumps({"at": clock.wall, "sessions": sessions}))
    registry.flush()


def sign_off(registry: Registry, session_ids: Iterable[str]) -> None:
    """Note how far the history of these sessions goes, once the client says nothing more.

    A client from before A86 neither reads the record nor deletes it. Where one has run since, as
    after a step back to an older version, the history has gone on, and what the record says of the
    session is long over: its messages would be sent a second time.
    """
    registry.set_kv(HISTORY, json.dumps({name: registry.last_seq(name) for name in session_ids}))
    registry.flush()


def take(registry: Registry, clock: Clock) -> Record | None:
    """The record of the last stop, which is gone with this: it is good for one start.

    Without the sessions another client has gone on with since. A client that was killed before it
    signed off says nothing of that, and is believed.
    """
    raw = registry.get_kv(KEY)
    if raw is None:
        return None
    history = as_object(registry.get_kv(HISTORY) or "") or {}
    registry.put_back_kv(KEY, None)
    registry.put_back_kv(HISTORY, None)
    registry.flush()
    record = as_object(raw) or {}
    written, at = record.get("sessions"), record.get("at")
    if not isinstance(written, dict) or not isinstance(at, int | float):
        log.warning("what the last client left could not be read")
        return None
    read = {name: as_object(text) for name, text in written.items() if isinstance(text, str)}
    left = {
        name: packed
        for name, packed in read.items()
        if packed is not None and history.get(name) in (None, registry.last_seq(name))
    }
    return Record(left, away=max(0.0, clock.wall - at))
