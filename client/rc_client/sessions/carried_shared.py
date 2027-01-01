"""What the client knows of an attached Claude session, as the record of a stop keeps it (A86).

The CLI goes on in its terminal while the client is replaced, and everything in `SharedState` is
about that one process: its turn, its subagents, what it asks the person and what it was sent. Every
field is named here, in one of four groups, and a test holds a new one to be placed as well:

- `PLAIN` is carried as it is;
- `AGES` measure how long something may take to show, which stands still while no client runs;
- `OWN_FORM` have a form of their own below;
- `LEFT_BEHIND` belong to this client alone: keystrokes under way, which an update waits for
  (`busy.py`), and whether the CLI's bridge has dialled it.

The hooks that wait for an answer to a question or a plan are processes of their own. They come back
to the next client by the id they gave (`HookQuestion.id`), so the card keeps a place for each.
"""

from __future__ import annotations

from dataclasses import asdict, fields
from typing import Any

from ..agents.claude.calls import Call
from ..agents.claude.own_continue import OwnContinue
from .agents_at_work import Agent, AgentsAtWork
from .attach import Attachment, HookQuestion
from .carried import Clock, built
from .carried_items import pack_all, unpack_all
from .limit_dialog import Card, LimitEpisode, Mode
from .limit_menu import Menu, Row
from .limits import LimitStop
from .shared import SharedApproval, SharedQuestion, SharedState
from .typist import TypedCommand, Unconfirmed

PLAIN = frozenset(
    {
        "running",
        "working",
        "subagents",
        "inflight",
        "trigger",
        "by_channel",
        "hooked",
        "background",
        "inflight_at_stop",
        "limit_until_ms",
        "effort_ahead",
    }
)
AGES = frozenset(
    {
        "inflight_at",
        "asked_until",
        "renaming_until",
        "prompted_at",
        "command_at",
        "background_at",
        "queue_seen_at",
        "menu_rows_until",
    }
)
OWN_FORM = frozenset(
    {
        "attachment",
        "approvals",
        "question",
        "unconfirmed",
        "agents",
        "steers",
        "handed",
        "held_by_cli",
        "turn_at_stop",
        "limit",
        "limit_seen",
        "limit_ended",
        "own_word",
        "echo",
        "ended_calls",
    }
)
LEFT_BEHIND = frozenset({"typed", "stopping", "away"})

# What an episode of the usage-limit menu is made of, beside its card, rows, mode and times.
_EPISODE = ("said", "resets_at_ms", "hooked", "written", "limited", "auto", "asks", "recorded")
# The stop the transcript's reader holds: the same object, which is how it is told from a new one.
_READERS = "reader"


def pack(
    state: SharedState, turn: dict[str, Any] | None, read: LimitStop | None, clock: Clock
) -> dict[str, Any]:
    """The state as JSON values.

    `turn` is the session's, and `read` the usage-limit stop that the transcript's reader holds.
    """
    attachment = state.attachment
    packed: dict[str, Any] = {name: getattr(state, name) for name in sorted(PLAIN)}
    packed |= {name: clock.age(getattr(state, name)) for name in sorted(AGES)}
    packed["attachment"] = {
        "session_id": attachment.session_id,
        "cwd": attachment.cwd,
        "pid": attachment.pid,
        "claude_version": attachment.claude_version,
        "acks": attachment.acks,
        "job_id": attachment.job_id,
        "started": attachment.started,
    }
    packed["approvals"] = [_pack_prompt(each) for each in state.approvals.values()]
    packed["question"] = _pack_prompt(state.question) if state.question is not None else None
    if state.unconfirmed is not None:
        packed["unconfirmed"] = asdict(state.unconfirmed) | {
            "human_at": clock.wall_at(state.unconfirmed.human_at)
        }
    packed["agents"] = {
        "seen": {
            name: [clock.age(agent.began), clock.age(agent.alive)]
            for name, agent in state.agents.seen.items()
        },
        "stopped_at": clock.age(state.agents.stopped_at),
    }
    packed["steers"] = pack_all(state.steers, clock)
    packed["handed"] = pack_all(state.handed.values(), clock)
    packed["held_by_cli"] = list(state.held_by_cli)
    packed["turn_at_stop"] = state.turn_at_stop is not None and state.turn_at_stop is turn
    packed["limit"] = _pack_episode(state.limit, clock) if state.limit is not None else None
    packed["limit_seen"] = _pack_stop(state.limit_seen, read)
    packed["limit_ended"] = _pack_stop(state.limit_ended, read)
    packed["own_word"] = state.own_word.value if state.own_word is not None else None
    packed["echo"] = _pack_echo(state.echo, clock)
    packed["ended_calls"] = [[call.name, *call.needles] for call in state.ended_calls or ()]
    return packed


def unpack(
    packed: dict[str, Any], turn: dict[str, Any] | None, read: LimitStop | None, clock: Clock
) -> SharedState:
    """The state again, with no bridge in it yet: its CLI's dials this client in its own time.

    `turn` is the one the session gets back, and `read` what its reader holds again. Raises for what
    is no state.
    """
    state = SharedState(attachment=built(Attachment, packed["attachment"]), away=True)
    for name in PLAIN & packed.keys():
        setattr(state, name, packed[name])
    for name in AGES & packed.keys():
        setattr(state, name, clock.aged(packed[name]))
    session_id = state.attachment.session_id
    for raw in packed.get("approvals") or ():
        approval = built(SharedApproval, raw | {"hook": _place(raw, session_id)})
        state.approvals[approval.request_id] = approval
    question = packed.get("question")
    hook = _place(question, session_id) if question else None
    if question and hook is not None:
        state.question = built(SharedQuestion, question | {"hook": hook})
    unconfirmed = packed.get("unconfirmed")
    if unconfirmed:
        moment = clock.mono_at(unconfirmed["human_at"])
        state.unconfirmed = built(Unconfirmed, unconfirmed | {"human_at": moment})
    state.agents = _unpack_agents(packed.get("agents") or {}, clock)
    state.steers = unpack_all(packed.get("steers"), clock)
    state.handed = {
        str(item["message_id"]): item for item in unpack_all(packed.get("handed"), clock)
    }
    state.held_by_cli = dict.fromkeys(packed.get("held_by_cli") or ())
    state.turn_at_stop = turn if packed.get("turn_at_stop") else None
    episode = packed.get("limit")
    state.limit = _unpack_episode(episode, clock) if episode else None
    state.limit_seen = _unpack_stop(packed.get("limit_seen"), read)
    state.limit_ended = _unpack_stop(packed.get("limit_ended"), read)
    word = packed.get("own_word")
    state.own_word = OwnContinue(word) if word else None
    echo = packed.get("echo")
    state.echo = _unpack_echo(echo, clock) if echo else None
    state.ended_calls = [
        Call("", str(name), tuple(needles)) for name, *needles in packed.get("ended_calls") or ()
    ]
    return state


def _pack_echo(echo: TypedCommand | None, clock: Clock) -> dict[str, Any] | None:
    """A command the CLI may be at still: nothing goes in meanwhile, and its row is no news.

    Not one that no app has been shown, whose row is then drawn like one typed by the person.
    """
    if echo is None or echo.bubble is not None:
        return None
    return {
        "command": echo.command,
        "aliases": list(echo.aliases),
        "passed": echo.passed,
        "entered_ms": echo.entered_ms,
        "expires_at": clock.age(echo.expires_at),
    }


def _unpack_echo(packed: dict[str, Any], clock: Clock) -> TypedCommand:
    times = {"expires_at": clock.aged(packed["expires_at"])}
    return built(TypedCommand, packed | times | {"aliases": tuple(packed["aliases"])})


def _pack_prompt(prompt: SharedApproval | SharedQuestion) -> dict[str, Any]:
    """A card, with the id of the hook that waits for its answer where there is one."""
    packed = {each.name: getattr(prompt, each.name) for each in fields(prompt)}
    hook = packed.pop("hook")
    packed["waits"] = {"id": hook.id, "tool": hook.tool} if hook is not None else None
    return packed


def _place(packed: dict[str, Any], session_id: str) -> HookQuestion | None:
    """The place the card keeps for its hook, which has to dial this client first."""
    waits = packed.get("waits")
    if not waits:
        return None
    return HookQuestion(
        session_id=session_id,
        cwd="",
        tool=str(waits["tool"]),
        input={},
        id=str(waits["id"]),
        away=True,
    )


def _unpack_agents(packed: dict[str, Any], clock: Clock) -> AgentsAtWork:
    agents = AgentsAtWork(stopped_at=clock.aged(packed.get("stopped_at")))
    for name, (began, alive) in (packed.get("seen") or {}).items():
        agents.seen[str(name)] = Agent(began=clock.mono - began, alive=clock.mono - alive)
    return agents


def _pack_episode(episode: LimitEpisode, clock: Clock) -> dict[str, Any]:
    return {name: getattr(episode, name) for name in _EPISODE} | {
        "mode": episode.mode.value,
        "menu": asdict(episode.menu) if episode.menu is not None else None,
        "card": asdict(episode.card) if episode.card is not None else None,
        "opened_at": clock.wall_at(episode.opened_at),
        "looked_at": clock.wall_at(episode.looked_at),
    }


def _unpack_episode(packed: dict[str, Any], clock: Clock) -> LimitEpisode:
    card, menu = packed.get("card"), packed.get("menu")
    return LimitEpisode(
        **{name: packed[name] for name in _EPISODE if name in packed},
        mode=Mode(packed["mode"]),
        menu=_unpack_menu(menu) if menu else None,
        card=built(Card, card) if card else None,
        opened_at=clock.mono_at(packed["opened_at"]) or 0.0,
        looked_at=clock.mono_at(packed["looked_at"]) or 0.0,
    )


def _unpack_menu(packed: dict[str, Any]) -> Menu:
    return Menu(tuple(built(Row, row) for row in packed["rows"]), tuple(packed["after"]))


def _pack_stop(stop: LimitStop | None, read: LimitStop | None) -> dict[str, Any] | str | None:
    if stop is None:
        return None
    return _READERS if stop is read else asdict(stop)


def _unpack_stop(packed: dict[str, Any] | str | None, read: LimitStop | None) -> LimitStop | None:
    if packed is None:
        return None
    return read if packed == _READERS else built(LimitStop, packed)  # type: ignore[arg-type]
