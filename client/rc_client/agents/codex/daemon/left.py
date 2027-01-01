"""What a runner leaves of its thread for the next client (A86).

The thread goes on in Codex's own process while the client is replaced, and what the client knew of
it beyond the session's own record was in the runner alone. `pack` makes JSON values of that as the
client stops. `unpack` reads them in the next one, which may be of another version: a part that is
missing or cannot be read is as it is in a new runner, and the others count all the same.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from ....logging_setup import logger
from ....sessions.carried import built
from ....sessions.limits import LimitStop
from ...roster import Subagent
from ..echoes import Echo, EchoLog
from ..translate import Begun
from .children import HeldTurn

log = logger("rc_client.codex.daemon.left")

# The parts that a runner has under the same name, as they are.
PLAIN = (
    "heard_until",
    "turn_id",
    "root_turn_id",
    "turn_started_at",
    "interrupting",
    "local_turn",
    "trigger",
    "held",
    "terminal_seen",
    "terminal_holds",
    "terminal_spoke",
    "echoes",
    "last_item_id",
)


@dataclass(slots=True)
class Left:
    """Where a thread was when the client stopped following it."""

    # When the client last listened to Codex, in milliseconds.
    heard_until: int | None = None
    # Codex's own id of the turn under way, of the one it is a part of, and of those that are over.
    turn_id: str | None = None
    root_turn_id: str | None = None
    turns_over: list[str] = field(default_factory=list)
    turn_started_at: int = 0
    interrupting: bool = False
    local_turn: bool = False
    trigger: str = "remote"
    held: HeldTurn | None = None
    terminal_seen: bool = False
    terminal_holds: bool = False
    terminal_spoke: bool = False
    # What the translator keeps of the thread and of its turn.
    usage: dict[str, Any] = field(default_factory=dict)
    reviewing: bool = False
    told: tuple[str, str] | None = None
    # The subagents at work, by how many seconds ago each was last heard of, and the list of all.
    children: dict[str, float] = field(default_factory=dict)
    subagents: list[Subagent] = field(default_factory=list)
    echoes: EchoLog = field(default_factory=EchoLog)
    cards: list[dict[str, Any]] = field(default_factory=list)
    # The items that ended, and how far each that is under way has been told.
    items_over: list[str] = field(default_factory=list)
    items: dict[str, Begun] = field(default_factory=dict)
    last_item_id: str | None = None


def pack(left: Left) -> dict[str, Any]:
    """All of it as JSON values."""
    echoes = left.echoes
    return asdict(left) | {
        "echoes": {
            "pending": [asdict(echo) for echo in echoes.pending],
            "items": list(echoes.items),
            "clients": sorted(echoes.clients),
        }
    }


def unpack(packed: dict[str, Any]) -> Left:
    """What of it can be read."""
    left = Left()
    for name, read in _READERS.items():
        if name not in packed:
            continue
        try:
            setattr(left, name, read(packed[name]))
        except (AttributeError, KeyError, TypeError, ValueError):
            log.warning("a part of what the last client left could not be read", part=name)
    return left


# ----------------------------------------------------------------- the parts


def _a[T](kind: type[T]) -> Callable[[Any], T]:
    """A value of exactly this kind: a bool is no number here."""

    def read(value: Any) -> T:
        if type(value) is not kind:
            raise TypeError(f"not a {kind.__name__}")
        return value

    return read


def _maybe[T](read: Callable[[Any], T]) -> Callable[[Any], T | None]:
    return lambda value: None if value is None else read(value)


def _list_of[T](read: Callable[[Any], T]) -> Callable[[Any], list[T]]:
    return lambda value: [read(each) for each in _a(list)(value)]


def _by_id[T](read: Callable[[Any], T]) -> Callable[[Any], dict[str, T]]:
    return lambda value: {name: read(each) for name, each in _a(dict)(value).items()}


def _told(value: Any) -> tuple[str, str]:
    turn_id, reason = value
    return _a(str)(turn_id), _a(str)(reason)


def _held(value: dict[str, Any]) -> HeldTurn:
    limit = value.get("limit")
    return built(HeldTurn, value | {"limit": built(LimitStop, limit) if limit else None})


def _echo(value: dict[str, Any]) -> Echo:
    return built(Echo, value | {"attachments": tuple(value.get("attachments") or ())})


def _echoes(value: dict[str, Any]) -> EchoLog:
    echoes = EchoLog()
    echoes.pending.extend(_list_of(_echo)(value["pending"]))
    echoes.items.extend(_list_of(_a(str))(value["items"]))
    echoes.clients.update(_list_of(_a(str))(value["clients"]))
    return echoes


_READERS: dict[str, Callable[[Any], Any]] = {
    "heard_until": _maybe(_a(int)),
    "turn_id": _maybe(_a(str)),
    "root_turn_id": _maybe(_a(str)),
    "turns_over": _list_of(_a(str)),
    "turn_started_at": _a(int),
    "interrupting": _a(bool),
    "local_turn": _a(bool),
    "trigger": _a(str),
    "held": _maybe(_held),
    "terminal_seen": _a(bool),
    "terminal_holds": _a(bool),
    "terminal_spoke": _a(bool),
    "usage": _a(dict),
    "reviewing": _a(bool),
    "told": _maybe(_told),
    "children": _by_id(float),
    "subagents": _list_of(lambda value: built(Subagent, value)),
    "echoes": _echoes,
    "cards": _list_of(_a(dict)),
    "items_over": _list_of(_a(str)),
    "items": _by_id(lambda value: built(Begun, value)),
    "last_item_id": _maybe(_a(str)),
}
