"""The record a client leaves as it stops, and what the next one reads in it (A86).

What the client knows of an attached session either comes back as it was or has a reason here to
stay behind. A record that cannot be read costs what cannot be read and no more. And the reader of
a transcript goes on in the middle of anything as if it had never stopped. `test_carry_over.py`
plays the two clients around the record.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterator
from dataclasses import MISSING, Field, asdict, dataclass, fields, is_dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from rc_client import attachments
from rc_client.agents.claude import tail_state, transcripts
from rc_client.agents.claude.calls import Call
from rc_client.agents.claude.own_continue import OwnContinue
from rc_client.agents.claude.transcripts import NameRows, TranscriptTailer
from rc_client.registry import Registry
from rc_client.sessions import carried_items, carried_shared
from rc_client.sessions.agents_at_work import Agent, AgentsAtWork
from rc_client.sessions.attach import Attachment, HookQuestion
from rc_client.sessions.carried import (
    FRESH_FOR,
    HISTORY,
    KEY,
    Clock,
    Record,
    sign_off,
    take,
    write,
)
from rc_client.sessions.command_lines import CommandLine
from rc_client.sessions.limit_dialog import Card, LimitEpisode, Mode
from rc_client.sessions.limit_menu import Menu, Row
from rc_client.sessions.limits import LimitStop
from rc_client.sessions.shared import SharedApproval, SharedQuestion, SharedState, pending_item
from rc_client.sessions.typist import TypedCommand, Unconfirmed
from rc_client.tailing import FileTail

Rows = list[dict[str, Any]]


@dataclass(frozen=True)
class Side:
    """One of the two clients: its clocks, and how long no client had run when it read them."""

    clock: Clock
    gap: float = 0.0

    def since(self, seconds: float) -> float:
        """Since when something is so that was so for `seconds` at the stop: the gap adds none."""
        return self.clock.mono - seconds

    def ago(self, seconds: float) -> float:
        """When something happened, `seconds` before the stop."""
        return self.clock.mono - self.gap - seconds


# The monotonic clock of each began somewhere else.
LAST = Side(Clock(wall=1_800_000_000.0, mono=5_000.0))
NEXT = Side(Clock(wall=1_800_000_007.5, mono=42.0), gap=7.5)

# The session's turn, the usage-limit stop its reader holds, and one the reader has read past.
TURN = {"turn_id": "turn-1", "started_at": 1_799_999_990_000}
READ = LimitStop(300, 1_800_018_000_000, "You've hit your 5-hour limit", 1_799_999_995_000)
PAST = LimitStop(10_080, 1_800_600_000_000, "You've hit your weekly limit", 1_799_000_000_000)


def over_json(value: Any) -> Any:
    return json.loads(json.dumps(value))


def message(side: Side, request_id: str, **extra: Any) -> dict[str, Any]:
    """A message with all that one ever gets, as the client on this side holds it."""
    return {
        "id": request_id,
        "text": "look at this",
        "ts": 1_799_999_970_123,
        "attachments": [
            {"name": "shot.png", "mime": "image/png", "data": "iVBORw0KGgo="},
            {"name": "log.txt", "mime": "text/plain", "upload_id": "up-1", "size": 9_000_000},
        ],
        "written": [
            attachments.Attachment("shot.png", "image/png", 8, "/state/files/shot.png"),
            attachments.Attachment("log.txt", "text/plain", 9_000_000, "/state/log.txt", "up-1"),
        ],
        "message_id": f"m-{request_id}",
        "block_id": request_id,
        "source": "remote",
        "mode": "queue",
        "command": CommandLine("compact", "the tests", ("summarise", "squash")),
        "arrived": side.ago(30.0),
        "unsent_at": side.ago(9.0),
        "passed_at": side.since(6.0),
        "in_use_since": side.since(11.0),
        "retries": 2,
        "free_retries": 1,
        "shown": "absorbed",
        "lost": True,
        "at_stop": True,
        **extra,
    }


def hook(side: Side, tool: str, name: str) -> HookQuestion:
    """The hook behind a card, or the place the next client keeps until that hook dials it."""
    if side is NEXT:
        return HookQuestion("sess-1", "", tool, {}, id=name, away=True)
    return HookQuestion("sess-1", "/repo", tool, {"plan": "# Mend it"}, id=name)


def approvals(side: Side) -> dict[str, SharedApproval]:
    """A plan whose hook waits, and a command that waits for its answer over the bridge."""
    plan = SharedApproval(
        "approval-2",
        "",
        "approval:approval-2",
        "ExitPlanMode",
        "Mend it",
        {"plan": "# Mend it"},
        plan={"text": "# Mend it", "truncated": False},
        hook=hook(side, "ExitPlanMode", "hook-plan"),
        raised=1_799_999_980.0,
    )
    command = SharedApproval(
        "approval-1",
        "chan-1",
        "approval:approval-1",
        "Bash",
        "make",
        {"command": "make"},
        raised=1_799_999_985.0,
        call="toolu_7",
    )
    return {card.request_id: card for card in (plan, command)}


def question(side: Side) -> SharedQuestion:
    return SharedQuestion(
        "question-1",
        "question:question-1",
        [{"id": "q0", "prompt": "Which?", "options": [{"id": "a", "label": "A"}]}],
        hook=hook(side, "AskUserQuestion", "hook-question"),
        raised=1_799_999_988.0,
        call="toolu_9",
    )


def episode(side: Side) -> LimitEpisode:
    """The usage-limit menu, read whole and shown as a card, with a key on its way to it."""
    rows = (Row(1, "Stop and wait for limit to reset", "stop_wait"), Row(2, "Wait here", "wait"))
    return LimitEpisode(
        said="You've hit your 5-hour limit",
        resets_at_ms=1_800_018_000_000,
        hooked=True,
        written=True,
        limited=False,
        mode=Mode.DRIVEN,
        menu=Menu(rows, after=("? for shortcuts",)),
        card=Card("limit-1", "limit:limit-1", {"id": "q0", "options": [{"id": "wait"}]}),
        auto=True,
        asks=True,
        recorded=True,
        opened_at=side.ago(25.0),
        looked_at=side.ago(3.5),
        typing=side is LAST,
        went=side is LAST,
    )


def session(side: Side) -> SharedState:
    """An attached session with something in every field, which no real one has all at once."""
    stops = side is LAST
    return SharedState(
        attachment=Attachment(
            "sess-1", "/repo", 4242, "2.1.358", acks=True, job_id="job-7", started="Jan 1 21:13"
        ),
        running=True,
        working=True,
        subagents=True,
        inflight="m-flight",
        inflight_at=side.since(2.0),
        trigger="remote",
        approvals=approvals(side),
        by_channel={"chan-1": "approval-1"},
        question=question(side),
        typed=TypedCommand("/model haiku") if stops else None,
        echo=TypedCommand(
            "/compact",
            aliases=("/summarise",),
            passed=True,
            entered_ms=1_799_999_960_000,
            expires_at=side.since(-20.0),
        ),
        asked_until=side.since(-4.0),
        renaming_until=side.since(-3.0),
        unconfirmed=Unconfirmed(side.ago(40.0), "rename", "/rename Ledger", "It may be there."),
        hooked=True,
        prompted_at=side.since(65.0),
        command_at=side.since(8.0),
        stopping=stops,
        background=3,
        background_at=side.since(70.0),
        agents=AgentsAtWork(
            {
                "agent-z": Agent(began=side.since(90.0), alive=side.since(5.0)),
                "agent-a": Agent(began=side.since(80.0), alive=side.since(1.0)),
            },
            stopped_at=side.since(1.5),
        ),
        steers=[message(side, "steer-2"), message(side, "steer-1", source="resume")],
        handed={"m-handed": message(side, "handed")},
        held_by_cli={"m-second": None, "m-first": None},
        queue_seen_at=side.since(9.0),
        inflight_at_stop=True,
        turn_at_stop=TURN,
        limit=episode(side),
        limit_until_ms=1_800_018_000_000,
        limit_seen=READ,
        limit_ended=PAST,
        own_word=OwnContinue.GAVE_UP,
        effort_ahead="xhigh",
        menu_rows_until=side.since(-20.0),
        away=not stops,
        ended_calls=[Call("", "Bash", ('"make deploy"',))],
    )


def carried_over(
    state: SharedState, change: Callable[[dict[str, Any]], Any] = lambda packed: None
) -> SharedState:
    """The state in the next client, where the session has `TURN` and its reader holds `READ`.

    `change` is made to the record on its way.
    """
    packed = over_json(carried_shared.pack(state, TURN, READ, LAST.clock))
    change(packed)
    return carried_shared.unpack(packed, TURN, READ, NEXT.clock)


# ------------------------------------------------------------ a place for everything

# What a session is made of: the fields that are written down, and why the others are not. Whoever
# adds a field has to say here what becomes of it when the client is replaced.
MADE_OF: dict[type[Any], tuple[str, dict[str, str]]] = {
    Attachment: (
        "session_id cwd pid claude_version acks job_id started",
        {
            "writer": "the connection of the bridge, which ends with the client",
            "_waiting": "who waits for a confirmation in this client",
            "_unclaimed": "the confirmations nobody has waited for yet",
        },
    ),
    SharedApproval: (
        "request_id channel_id block_id tool title input plan hook raised call",
        {},
    ),
    SharedQuestion: ("request_id block_id questions hook raised call", {}),
    HookQuestion: (
        "session_id tool id",
        {
            "cwd": "nobody asks for it once the card is up",
            "input": "the card says it",
            "writer": "the connection of the hook, which ends with the client",
            "away": "true of every hook until it has dialled the next client",
        },
    ),
    Unconfirmed: ("human_at name letters said", {}),
    TypedCommand: (
        "command aliases passed entered_ms expires_at",
        {
            "confirms": "said by a change of settings alone, which the stop waits for",
            "done": "who waits for that in this client",
            "seen": "goes with `confirms`",
            "by_title": "a rename's, which the stop waits for as well",
            "bubble": "a command that is still to be drawn is left behind",
        },
    ),
    AgentsAtWork: ("seen stopped_at", {}),
    Agent: ("began alive", {}),
    LimitEpisode: (
        "said resets_at_ms hooked written limited mode menu card auto asks recorded "
        "opened_at looked_at",
        {
            "typing": "a key under way, which an update waits for",
            "went": "what tells that key that the menu is gone",
            "task": "what follows the menu in this client",
        },
    ),
    Card: ("request_id block_id question", {}),
    Menu: ("rows after", {}),
    Row: ("number label kind", {}),
    LimitStop: ("window_minutes resets_at_ms said at_ms", {}),
    attachments.Attachment: ("name mime size path upload_id", {}),
    CommandLine: ("name argument aliases", {}),
    TranscriptTailer: (
        "path cwd tools awaiting_reply turn_trigger typed stop_reason last_message limit tail "
        "steered expanding compacting open_calls names turns",
        {},
    ),
    Call: (
        "name needles",
        {
            "id": "a prompt does not say it",
            "at": "it has ended, and is asked about only once more",
            "closed": "as `at`",
            "failed": "as `at`",
            "answers": "a question's alone",
        },
    ),
    FileTail: (
        "path offset",
        {
            "identity": "taken from the file at the first read, as at every other start",
            "skipped_records": "a count of this client's",
        },
    ),
    NameRows: ("until", {}),
}


def test_every_field_of_an_attached_session_has_one_place() -> None:
    groups = [
        carried_shared.PLAIN,
        carried_shared.AGES,
        carried_shared.OWN_FORM,
        carried_shared.LEFT_BEHIND,
    ]
    placed = sorted(name for group in groups for name in group)
    assert placed == sorted(each.name for each in fields(SharedState))


@pytest.mark.parametrize("kind", MADE_OF, ids=lambda kind: kind.__name__)
def test_every_field_of_what_is_in_it_is_written_down_or_left_for_a_reason(kind: type[Any]) -> None:
    written, left = MADE_OF[kind]
    assert sorted([*written.split(), *left]) == sorted(each.name for each in fields(kind))


def inside(value: Any) -> Iterator[Any]:
    """Every dataclass in a value, itself included."""
    if is_dataclass(value):
        yield value
        value = [getattr(value, each.name) for each in fields(value)]
    elif isinstance(value, dict):
        value = list(value.values())
    for each in value if isinstance(value, list | tuple) else ():
        yield from inside(each)


def at_rest(each: Field[Any]) -> Any:
    """What a field holds where nobody says anything."""
    return each.default if each.default_factory is MISSING else each.default_factory()


def test_the_session_of_these_tests_has_something_in_every_field() -> None:
    """Otherwise one could be lost on the way, or be taken for another kind of time, unseen."""
    told = {
        (type(part), each.name)
        for part in inside(session(LAST))
        for each in fields(part)
        if getattr(part, each.name) != at_rest(each)
    }
    wanted = {(SharedState, each.name) for each in fields(SharedState)} - {(SharedState, "away")}
    for kind in {type(part) for part in inside(session(NEXT))} - {SharedState}:
        wanted |= {(kind, name) for name in MADE_OF[kind][0].split()}
    assert wanted <= told, f"nothing in {wanted - told}"
    assert pending_item("words", "r1").keys() <= message(LAST, "r1").keys()


# ------------------------------------------------------------ an attached session


def test_everything_comes_back_as_it_was() -> None:
    """How long something may take to show stands still while no client runs: nothing can show.

    When something happened stays when it was. The cards keep a place for the hook behind each.
    What only the client that stops was doing is over, and the CLI's bridge has yet to dial.
    """
    assert carried_over(session(LAST)) == session(NEXT)


def test_what_came_first_is_still_first() -> None:
    state, back = session(LAST), carried_over(session(LAST))
    assert list(back.approvals) == list(state.approvals)
    assert list(back.held_by_cli) == list(state.held_by_cli)
    assert list(back.agents.seen) == list(state.agents.seen)


def test_the_turn_at_the_stop_is_the_session_s_own_again() -> None:
    """The row of a message written at its end ends that very turn, and no other."""
    assert carried_over(session(LAST)).turn_at_stop is TURN
    another = replace(session(LAST), turn_at_stop=dict(TURN))
    assert carried_over(another).turn_at_stop is None


def test_the_stop_the_reader_holds_is_still_told_from_a_new_one() -> None:
    """The reader reports it on every read, and only the same object is the same stop."""
    back = carried_over(session(LAST))
    assert back.limit_seen is READ
    assert back.limit_ended is not None and asdict(back.limit_ended) == asdict(PAST)

    back = carried_over(replace(session(LAST), limit_seen=replace(READ), limit_ended=READ))
    assert back.limit_seen == READ and back.limit_seen is not READ
    assert back.limit_ended is READ


def test_a_hook_that_gave_no_name_leaves_a_place_that_none_can_take() -> None:
    """It is from before the names, and asks no second client."""
    state = session(LAST)
    assert state.question is not None
    state.question.hook.id = ""
    back = carried_over(state).question
    assert back is not None and (back.hook.id, back.hook.away) == ("", True)


def test_a_prompt_box_a_turn_may_have_emptied_is_still_to_be_looked_at() -> None:
    """Since then any look at the box is late enough, which no moment of a clock says."""
    state = session(LAST)
    state.may_type_again()
    back = carried_over(state).unconfirmed
    assert back is not None and back.human_at == -math.inf


@pytest.mark.parametrize("mode", list(Mode))
def test_a_menu_that_was_not_read_comes_back_without_rows_or_a_card(mode: Mode) -> None:
    seen = LimitEpisode(said="limit", mode=mode, opened_at=LAST.ago(2.0), looked_at=LAST.ago(1.0))
    back = carried_over(replace(session(LAST), limit=seen)).limit
    assert back == replace(seen, opened_at=NEXT.ago(2.0), looked_at=NEXT.ago(1.0))


def test_a_session_at_rest_comes_back_at_rest() -> None:
    back = carried_over(SharedState(Attachment("sess-1", "/repo", 4242, None)))
    assert back.attachment == Attachment("sess-1", "/repo", 4242, None)
    assert back.injectable and not back.shown_busy and not back.acting
    assert (back.question, back.unconfirmed, back.limit, back.own_word) == (None, None, None, None)
    assert (back.prompted_at, back.command_at, back.turn_at_stop) == (None, None, None)
    assert (back.approvals, back.steers, back.handed, back.held_by_cli) == ({}, [], {}, {})


def test_what_another_version_wrote_is_read_as_far_as_this_one_knows_it() -> None:
    """The last client is the older one, and the newer one where an update is taken back."""

    def newer(packed: dict[str, Any]) -> None:
        cards = [*packed["approvals"], packed["question"], packed["limit"]["card"]]
        for part in (packed, packed["attachment"], packed["unconfirmed"], *cards):
            part["mood"] = "curious"

    assert carried_over(session(LAST), newer) == session(NEXT)

    def older(packed: dict[str, Any]) -> None:
        for name in packed.keys() - {"attachment"}:
            del packed[name]

    bare = SharedState(session(NEXT).attachment, away=True, ended_calls=[])
    assert carried_over(session(LAST), older) == bare


def test_what_is_no_attached_session_is_refused() -> None:
    with pytest.raises(TypeError):
        carried_over(session(LAST), lambda packed: packed["attachment"].pop("pid"))


# ------------------------------------------------------------ the messages


def item_over(item: dict[str, Any]) -> dict[str, Any]:
    return carried_items.unpack(over_json(carried_items.pack(item, LAST.clock)), NEXT.clock)


def test_a_message_comes_back_as_it_was() -> None:
    """With the bytes of its small files, those it has on the disk, its command and its times."""
    assert item_over(message(LAST, "r1")) == message(NEXT, "r1")


def test_a_message_gets_nothing_it_did_not_have() -> None:
    queued = {"id": "q-1", "text": "next", "ts": 7, "attachments": [], "source": "remote"}
    assert item_over(queued) == queued
    bare = queued | {"command": CommandLine("clear"), "written": []}
    assert item_over(bare) == bare


def test_the_client_that_stops_still_has_the_message_it_wrote_down() -> None:
    item = message(LAST, "r1")
    carried_items.pack(item, LAST.clock)
    assert item == message(LAST, "r1")


@pytest.mark.parametrize(
    "spoilt",
    [
        "words",
        {"text": "next", "ts": 7},
        {"id": "q-1", "ts": 7},
        {"id": "q-1", "text": "next"},
        {"id": "q-1", "text": "next", "ts": "soon"},
        {"id": "q-1", "text": "next", "ts": 7, "arrived": None},
        {"id": "q-1", "text": "next", "ts": 7, "written": [{"name": "shot.png"}]},
        {"id": "q-1", "text": "/clear", "ts": 7, "command": {"argument": None}},
        {"id": "q-1", "text": "/clear", "ts": 7, "command": "clear"},
    ],
    ids=["words", "no id", "no text", "no ts", "ts", "time", "file", "unnamed command", "command"],
)
def test_what_is_no_message_is_refused(spoilt: Any) -> None:
    with pytest.raises((AttributeError, KeyError, TypeError, ValueError)):
        carried_items.unpack_all([spoilt], NEXT.clock)


# ------------------------------------------------------------ the record

SESSIONS = {"sess-1": json.dumps({"queue": [{"id": "q-1"}], "state": "running"})}


@pytest.fixture
def registry(tmp_path: Path) -> Iterator[Registry]:
    database = Registry(tmp_path / "state.sqlite3")
    yield database
    database.close()


def test_the_record_outlives_its_client_and_is_read_once(tmp_path: Path) -> None:
    """Read again at a later start it would bring back a turn that is long over."""
    last = Registry(tmp_path / "state.sqlite3")
    write(last, SESSIONS, LAST.clock)
    last.close()

    following = Registry(tmp_path / "state.sqlite3")
    record = take(following, NEXT.clock)
    assert record == Record({"sess-1": {"queue": [{"id": "q-1"}], "state": "running"}}, away=7.5)
    assert record.fresh
    following.close()

    later = Registry(tmp_path / "state.sqlite3")
    assert take(later, NEXT.clock) is None
    later.close()


async def test_the_record_is_on_the_disk_and_off_it_at_once(tmp_path: Path) -> None:
    """Either client may be killed the moment after, and what it has in memory goes with it.

    A registry keeps nothing in memory where no event loop runs, so this needs one.
    """
    client, disk = Registry(tmp_path / "state.sqlite3"), Registry(tmp_path / "state.sqlite3")
    write(client, SESSIONS, LAST.clock)
    assert disk.get_kv(KEY) is not None
    take(client, NEXT.clock)
    assert disk.get_kv(KEY) is None
    client.close()
    disk.close()


def test_a_client_that_was_killed_has_left_nothing(registry: Registry) -> None:
    assert take(registry, NEXT.clock) is None


@pytest.mark.parametrize("signed", [True, False], ids=["signed off", "killed before"])
def test_a_session_another_client_has_gone_on_with_is_left_as_it_is(
    registry: Registry, monkeypatch: pytest.MonkeyPatch, signed: bool
) -> None:
    """One from before the record leaves it there, and may have sent its messages meanwhile."""
    history = {"sess-1": 7, "sess-2": 3}
    monkeypatch.setattr(registry, "last_seq", history.__getitem__)
    write(registry, dict.fromkeys(history, "{}"), LAST.clock)
    if signed:
        sign_off(registry, history)
    history["sess-1"] = 9
    record = take(registry, NEXT.clock)
    assert record is not None
    assert list(record.sessions) == (["sess-2"] if signed else ["sess-1", "sess-2"])
    assert registry.get_kv(HISTORY) is None


def test_what_was_noted_at_the_stop_before_says_nothing_of_this_one(registry: Registry) -> None:
    registry.set_kv(HISTORY, json.dumps({"sess-1": 5}))
    write(registry, SESSIONS, LAST.clock)
    record = take(registry, NEXT.clock)
    assert record is not None and list(record.sessions) == ["sess-1"]


def test_a_command_no_app_has_been_shown_is_left_behind() -> None:
    """Its row, should it come, is drawn then."""
    last = session(LAST)
    assert last.echo is not None
    last.echo.bubble = last.echo.show
    assert carried_over(last).echo is None


def test_a_session_that_cannot_be_read_spoils_no_other(registry: Registry) -> None:
    spoilt: dict[str, Any] = {"cut short": '{"queue": [', "a list": "[1]", "no text": {"queue": []}}
    registry.set_kv(KEY, json.dumps({"at": LAST.clock.wall, "sessions": spoilt | SESSIONS}))
    record = take(registry, NEXT.clock)
    assert record is not None and list(record.sessions) == ["sess-1"]


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "no json",
        "[]",
        json.dumps({"at": LAST.clock.wall}),
        json.dumps({"sessions": SESSIONS}),
        json.dumps({"at": "yesterday", "sessions": SESSIONS}),
        json.dumps({"at": LAST.clock.wall, "sessions": ["sess-1"]}),
    ],
    ids=["nothing", "words", "a list", "no sessions", "no time", "no such time", "no names"],
)
def test_a_record_that_cannot_be_read_is_gone_all_the_same(registry: Registry, raw: str) -> None:
    """Or every start from now on would try it again."""
    registry.set_kv(KEY, raw)
    assert take(registry, NEXT.clock) is None
    assert registry.get_kv(KEY) is None


def test_a_record_of_no_session_is_a_record(registry: Registry) -> None:
    write(registry, {}, LAST.clock)
    assert take(registry, NEXT.clock) == Record({}, away=7.5)


@pytest.mark.parametrize(
    ("gone", "away", "fresh"),
    [(FRESH_FOR, 600.0, True), (FRESH_FOR + 0.5, 600.5, False), (-3600.0, 0.0, True)],
    ids=["ten minutes", "longer", "a clock set back"],
)
def test_what_an_agent_was_doing_is_believed_for_ten_minutes(
    registry: Registry, gone: float, away: float, fresh: bool
) -> None:
    """A clock that was set back meanwhile says nothing of how long it was."""
    write(registry, SESSIONS, LAST.clock)
    record = take(registry, Clock(wall=LAST.clock.wall + gone, mono=1.0))
    assert record is not None and (record.away, record.fresh) == (away, fresh)


# ------------------------------------------------------------ the reader

BEGAN = 1_000.0


class Clocks:
    """The clocks the reader and its record look at, which stand still until a test moves them."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = BEGAN
        monkeypatch.setattr(transcripts, "now_ms", lambda: int(self.now * 1000))
        monkeypatch.setattr(transcripts, "time", self)
        monkeypatch.setattr(tail_state, "time", self)

    def monotonic(self) -> float:
        return self.now


@pytest.fixture
def clocks(monkeypatch: pytest.MonkeyPatch) -> Clocks:
    return Clocks(monkeypatch)


def recorded(name: str) -> dict[str, Rows]:
    """The lists of rows recorded from a real Claude Code under this name."""
    path = Path(__file__).parent / "fixtures" / "claude" / f"{name}.json"
    rows: dict[str, Rows] = json.loads(path.read_text(encoding="utf-8"))["rows"]
    return rows


COMMANDS = recorded("command-rows-2.1.358")
COMPACTIONS = recorded("compact-rows-2.1.291")
LIMITS = recorded("limit-rows-2.1.358")


def user(uuid: str, text: str, **extra: Any) -> dict[str, Any]:
    """A user row as the CLI files its own; one of somebody's words names its origin as well."""
    return {"type": "user", "uuid": uuid, "message": {"role": "user", "content": text}, **extra}


def says(
    uuid: str, *blocks: dict[str, Any], stop: str = "tool_use", **extra: Any
) -> dict[str, Any]:
    """An assistant row. Every row of a message says how the whole of it ended."""
    content = {"id": f"msg-{uuid}", "content": list(blocks), "stop_reason": stop}
    return {"type": "assistant", "uuid": uuid, "message": content, **extra}


def ends(uuid: str, text: str, **extra: Any) -> dict[str, Any]:
    return says(uuid, {"type": "text", "text": text}, stop="end_turn", **extra)


def failed(uuid: str, text: str, **extra: Any) -> dict[str, Any]:
    return ends(uuid, text, isApiErrorMessage=True, **extra)


def call(call_id: str, tool: str, **told: Any) -> dict[str, Any]:
    return says(call_id, {"type": "tool_use", "id": call_id, "name": tool, "input": told})


def answer(call_id: str, output: str, **extra: Any) -> dict[str, Any]:
    block = {"type": "tool_result", "tool_use_id": call_id, "content": output}
    content = {"role": "user", "content": [block | extra]}
    return {"type": "user", "uuid": f"answer-{call_id}", "message": content}


def beside(kind: str, **told: Any) -> dict[str, Any]:
    """A row the CLI writes beside the conversation, where a round of calls is over."""
    return {"type": "attachment", "version": "2.1.358", "attachment": {"type": kind, **told}}


def queue(operation: str, content: str = "", **extra: Any) -> dict[str, Any]:
    return {"type": "queue-operation", "operation": operation, "content": content, **extra}


def tagged(message_id: str, text: str) -> str:
    return f'<channel source="rc" origin="app" message_id="{message_id}">\n{text}\n</channel>'


HUMAN = {"kind": "human"}
REPORT = (
    '<teammate-message teammate_id="recon" color="green">\n'
    '{"type":"idle_notification","from":"recon","idleReason":"available","result":"All read."}\n'
    "</teammate-message>"
)
QUOTA = {"rateLimitType": "five_hour", "resetsAt": 1_800_018_000, "status": "rejected"}

# A conversation with something of everything that a reader has to remember from row to row.
LONG: Rows = [
    {"type": "permission-mode", "permissionMode": "acceptEdits"},
    user("u1", "mend the tests", origin=HUMAN),
    says("a1", {"type": "thinking", "thinking": "Two of them fail."}, effort="high"),
    says("a2", {"type": "text", "text": "Let me look."}),
    call("t1", "Bash", command="make"),
    call("t2", "Read", file_path="/repo/a.py"),
    call("t3", "TodoWrite", todos=[{"content": "Mend", "status": "pending"}]),
    answer("t2", "import os"),
    answer("t1", "1 failed", is_error=True),
    answer("t3", "Todos have been modified"),
    # The round of calls is over: a hook hands a message over, and the CLI folds in what was typed.
    queue("remove", reason="absorbed_mid_turn"),
    beside("hook_success", hookEvent="PostToolBatch"),
    beside("hook_additional_context", content=[tagged("m-steer", "also the docs")]),
    beside("queued_command", prompt="and the notes", commandMode="prompt", origin=HUMAN),
    beside("total_tokens_reminder"),
    call("t4", "AskUserQuestion", questions=[{"question": "Which?"}]),
    answer("t4", "A") | {"toolUseResult": {"answers": {"Which?": "A"}}},
    call("t5", "Edit", file_path="/repo/a.py", old_string="1", new_string="2"),
    answer("t5", "done"),
    ends("a3", "Mended."),
    # Somebody's `Stop` hook sends the turn on, and the person stops it.
    user("h1", "Stop hook feedback:\nrun the tests", isMeta=True),
    call("t6", "Bash", command="make test"),
    user("i1", "[Request interrupted by user for tool use]"),
    # Of two messages in the CLI's queue the person takes one back, and the other starts a turn.
    queue("enqueue", tagged("m-1", "stop")),
    queue("enqueue", tagged("m-2", "go on")),
    queue("popOne", tagged("m-1", "stop")),
    user("c1", tagged("m-2", "go on"), isMeta=True, origin={"kind": "channel", "server": "rc"}),
    # A request breaks off behind a call, which runs all the same. The next one meets the limit.
    call("t7", "Bash", command="make"),
    failed("e1", "API Error: Connection lost"),
    answer("t7", "ok"),
    failed("e2", "You've hit your 5-hour limit", error="rate_limit", quotaLimits=QUOTA),
    *COMMANDS["rename"],
    *COMMANDS["skill"],
    user("m1", REPORT, isMeta=True, origin={"kind": "peer"}),
    ends("a4", "Noted."),
    *COMPACTIONS["done"],
]
CONVERSATIONS = {
    "a long one": LONG,
    **{f"command: {name}": rows for name, rows in COMMANDS.items()},
    **{f"compaction: {name}": rows for name, rows in COMPACTIONS.items()},
    **{f"limit: {name}": rows for name, rows in LIMITS.items()},
}


def a_reader() -> TranscriptTailer:
    return TranscriptTailer(path="/transcript.jsonl", cwd="/repo")


def read_on(reader: TranscriptTailer, rows: Rows, clocks: Clocks, begin: int = 0) -> list[Any]:
    """What a reader says of each row from `begin` on, each of them read a second after the last."""
    said = []
    for index, row in enumerate(rows[begin:], start=begin):
        clocks.now = BEGAN + index
        names = reader.only_names([row])
        said.append((names, [(emit.kind, emit.fields) for emit in reader.translate(row)]))
    return said


def known(reader: TranscriptTailer, clocks: Clocks) -> dict[str, Any]:
    """All that a reader knows; of the calls it has read, those whose answers are still to come."""
    knows = {each.name: getattr(reader, each.name) for each in fields(reader)}
    knows["tools"] = {call_id: reader.tools[call_id] for call_id in reader.open_calls}
    knows["limit"] = reader.limit and asdict(reader.limit)
    knows["names"] = max(0.0, reader.names.until - clocks.now)
    return knows


def handed_on(reader: TranscriptTailer) -> TranscriptTailer:
    """The reader of the next client, which goes on from where this one stands."""
    return tail_state.unpack(over_json(tail_state.pack(reader)))


@pytest.mark.parametrize("name", CONVERSATIONS)
def test_a_reader_goes_on_in_the_middle_of_anything(name: str, clocks: Clocks) -> None:
    """Wherever the client stops, the next one says of every later row what this one would have."""
    rows, whole = CONVERSATIONS[name], a_reader()
    all_said = read_on(whole, rows, clocks)
    at_the_end = known(whole, clocks)
    for cut in range(len(rows) + 1):
        clocks.now, last = BEGAN, a_reader()
        read_on(last, rows[:cut], clocks)
        following = handed_on(last)
        assert known(following, clocks) == known(last, clocks), f"cut before row {cut}"
        assert read_on(following, rows, clocks, cut) == all_said[cut:], f"cut before row {cut}"
        assert known(following, clocks) == at_the_end, f"cut before row {cut}"


def test_the_long_conversation_leaves_something_in_every_field_of_its_reader(
    clocks: Clocks,
) -> None:
    """Otherwise a field could be lost on the way and no cut would show it."""
    reader, nothing, told = a_reader(), known(a_reader(), clocks), set()
    for index in range(len(LONG)):
        read_on(reader, LONG[: index + 1], clocks, index)
        told |= {name for name, value in known(reader, clocks).items() if value != nothing[name]}
    assert nothing.keys() - told == {"path", "cwd", "tail"}, "which a file has below"


def test_only_the_calls_that_still_run_are_written_down(clocks: Clocks) -> None:
    """A long session has made thousands, with whole files in them, and no row asks for them."""
    reader = a_reader()
    read_on(reader, LONG[:8], clocks)
    assert sorted(reader.tools) == ["t1", "t2", "t3"]
    assert sorted(tail_state.pack(reader)["tools"]) == ["t1", "t3"]


def test_the_rows_of_a_rename_have_as_long_to_come_as_they_had(clocks: Clocks) -> None:
    """They move no session up the list, and the next client may be there between two of them."""
    *command, _output, note = COMMANDS["rename"]
    last = a_reader()
    assert last.only_names(command)
    clocks.now += 4.0
    packed = over_json(tail_state.pack(last))
    for waited, own in ((5.5, True), (6.0, False)):
        clocks.now = NEXT.clock.mono
        following = tail_state.unpack(packed)
        clocks.now += waited
        assert following.only_names([note]) is own


def append(path: Path, rows: Rows) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.writelines(json.dumps(row) + "\n" for row in rows)


def test_the_next_reader_reads_the_file_on_from_where_the_last_one_stopped(
    tmp_path: Path,
) -> None:
    """Nothing twice and nothing missing."""
    for cut in range(len(LONG) + 1):
        path = tmp_path / f"cut-{cut}.jsonl"
        append(path, LONG[:cut])
        last = TranscriptTailer(path=str(path), cwd="/repo")
        assert last.read_new() == LONG[:cut]
        append(path, LONG[cut:])
        following = handed_on(last)
        assert following.read_new() == LONG[cut:], f"cut before row {cut}"
        assert (following.read_new(), following.cwd) == ([], "/repo")


def test_a_row_the_cli_was_writing_at_the_stop_is_read_whole_by_the_next_reader(
    tmp_path: Path,
) -> None:
    path, row = tmp_path / "transcript.jsonl", json.dumps(LONG[1])
    append(path, LONG[:1])
    with path.open("a", encoding="utf-8") as handle:
        handle.write(row[:20])
        handle.flush()
        last = TranscriptTailer(path=str(path), cwd="/repo")
        assert last.read_new() == LONG[:1]
        handle.write(row[20:] + "\n")
    assert handed_on(last).read_new() == [LONG[1]]


def test_a_reader_written_down_by_another_version_goes_on_with_what_is_known() -> None:
    reader = tail_state.unpack({"path": "/transcript.jsonl", "cwd": "/repo", "offset": 12})
    assert reader.offset == 12 and not reader.busy and not reader.open_calls
    assert not reader.only_names(COMMANDS["rename"][-1:])


@pytest.mark.parametrize("missing", ["path", "cwd", "offset"])
def test_what_is_no_reader_is_refused(missing: str) -> None:
    packed = tail_state.pack(a_reader())
    del packed[missing]
    with pytest.raises(KeyError):
        tail_state.unpack(packed)
