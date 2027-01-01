"""What a Codex runner leaves for the next client, and what that makes of it (A86)."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.base import outlives
from rc_client.agents.codex import plugin
from rc_client.agents.codex.daemon import left
from rc_client.agents.codex.daemon.approvals import COMMAND_METHOD
from rc_client.agents.codex.daemon.children import HeldTurn
from rc_client.agents.codex.daemon.left import Left
from rc_client.agents.codex.daemon.server_process import goes_on_without_us, outside_our_group
from rc_client.agents.codex.daemon.standing import ENDED, UNDER_WAY, Standing
from rc_client.agents.codex.echoes import Echo, EchoLog
from rc_client.agents.codex.translate import MAX_LEFT_CHARS, Begun, CodexTranslator
from rc_client.agents.registry import RunnerSpec
from rc_client.agents.roster import Subagent
from rc_client.errors import AgentStarting
from rc_client.sessions import carried
from rc_client.sessions.busy import busy_sessions
from rc_client.sessions.limits import LimitStop
from tests.codex_restart_helpers import CLOSING, Client, CodexMachine, command
from tests.codex_restart_helpers import codex as codex
from tests.test_codex_daemon_sessions import THREAD, agents, settle

# ------------------------------------------------------------ a place for everything

# Whoever gives a runner another field says here, or in `left.PLAIN`, what becomes of it when the
# client is replaced. First the parts of `Left` that are made of a field with another name.
TAKEN_FROM = {
    "turns_over": "completed_turn_ids",
    **dict.fromkeys(("usage", "reviewing", "told"), "translator"),
    "children": "children",
    "subagents": "roster",
    "cards": "dialogs",
    **dict.fromkeys(("items", "items_over"), "standing"),
}
# And the fields that are not left, by the reason.
NOT_LEFT = {
    "made by the hub out of the session's own record": ("channel",),
    "given to every runner by the service": (
        *("client", "cwd", "catalog", "thread_id", "thread_config", "created_here", "starting"),
        *("on_turn_end", "on_control_change", "on_thread_id", "on_closing"),
    ),
    "in the session's own record": ("model", "permission_mode", "effort", "speed"),
    "said by Codex to whoever resumes the thread": ("sandbox", "listed"),
    "how this connection and this client came to the thread": (
        *("subscribed", "resume_refused", "caught_up", "joining"),
    ),
    "between the tasks of one client": (
        *("turn_epoch", "activity_epoch", "start_requests", "notification_lock"),
        *("turn_done", "turn_began", "last_output_flush"),
    ),
}


async def test_every_field_of_a_runner_is_left_or_stays_behind_for_a_reason(
    codex: CodexMachine,
) -> None:
    client = await codex.at_work()
    has = sorted(name.removeprefix("_") for name in vars(client.runner))
    not_left = [name for names in NOT_LEFT.values() for name in names]
    assert has == sorted({*left.PLAIN, *TAKEN_FROM.values(), *not_left})
    assert sorted(each.name for each in fields(Left)) == sorted([*left.PLAIN, *TAKEN_FROM])


FULL = Left(
    heard_until=1_798_000_000_000,
    turn_id="turn-3",
    root_turn_id="turn-2",
    turns_over=["turn-0", "turn-1"],
    turn_started_at=1_797_999_000_000,
    interrupting=True,
    local_turn=True,
    trigger="resume",
    held=HeldTurn("completed", {"input_tokens": 7}, LimitStop(300, 1_798_100_000_000)),
    terminal_seen=True,
    terminal_holds=True,
    terminal_spoke=True,
    usage={"input_tokens": 5},
    reviewing=True,
    told=("turn-1", "stream disconnected"),
    children={"child-1": 2.5},
    subagents=[Subagent("child-1", "review", "look at it", "working", started_at=5)],
    echoes=EchoLog(),
    cards=[{"method": "ask", "subject": ["call-1", ""], "block": {"request_id": "r-1"}}],
    items_over=["text-1"],
    items={"call-1": Begun(3, {"id": "call-1"}, "12 passed", 4)},
    last_item_id="text-1",
)
FULL.echoes.pending.append(Echo("read a.txt", "m-2", "this", ({"name": "a.txt", "size": 3},)))
FULL.echoes.items.append("prompt-1")
FULL.echoes.clients.add("rc")


def over_json(packed: dict[str, Any]) -> dict[str, Any]:
    read: dict[str, Any] = json.loads(json.dumps(packed))
    return read


def test_everything_comes_back_as_it_was() -> None:
    nothing = Left()
    for each in fields(Left):
        assert getattr(FULL, each.name) != getattr(nothing, each.name), "nothing to lose"
    assert left.unpack(over_json(left.pack(FULL))) == FULL
    assert left.unpack(over_json(left.pack(nothing))) == nothing


@pytest.mark.parametrize("name", [each.name for each in fields(Left)])
@pytest.mark.parametrize("spoilt", [object, "?", -1, [None], {"x": "y"}], ids=str)
def test_a_part_that_cannot_be_read_spoils_no_other(name: str, spoilt: Any) -> None:
    """One written by another version, or missing, is what it is in a new runner."""
    packed = over_json(left.pack(FULL))
    if spoilt is object:
        del packed[name]
    else:
        packed[name] = spoilt
    found = left.unpack(packed)
    for each in fields(Left):
        if each.name != name:
            assert getattr(found, each.name) == getattr(FULL, each.name)
    if spoilt is object:
        assert getattr(found, name) == getattr(Left(), name)


def spoil(runner: dict[str, Any]) -> dict[str, Any]:
    return {name: ["?"] for name in runner}


def rewrite(client: Client, change: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    """Have something else in the record that a client is about to read."""
    clock = carried.Clock()
    record = carried.take(client.registry, clock)
    assert record is not None
    packed = change(record.sessions[THREAD])
    carried.write(client.registry, {THREAD: json.dumps(packed)}, clock)


@pytest.mark.parametrize("becomes", [lambda runner: {}, spoil], ids=["nothing", "nonsense"])
async def test_a_thread_is_joined_with_whatever_was_left_of_it(
    codex: CodexMachine, becomes: Callable[[dict[str, Any]], dict[str, Any]]
) -> None:
    """The turn goes on, which is the session's own record to tell, and can be stopped."""
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await first.stop()
    second = codex.next_client()
    rewrite(second, lambda packed: packed | {"runner": becomes(packed["runner"])})
    await second.start()
    await second.caught_up()
    assert second.told("turn_started", "turn_completed") == []
    await second.hub.stop({"session_id": THREAD})
    assert codex.daemon.sent("turn/interrupt") == [{"threadId": THREAD, "turnId": "turn-1"}]
    await settle(lambda: second.endings() == [(turn["turn_id"], "interrupted")])


@pytest.mark.parametrize("spoilt", [{"subject": "call-1"}, {"answer": "yes"}], ids=str)
async def test_a_card_that_cannot_be_read_costs_itself_alone(
    codex: CodexMachine, spoilt: dict[str, Any]
) -> None:
    first = await codex.at_work()
    turn = first.shown()["turn"]
    await first.stop()
    second = codex.next_client()
    card = {"method": COMMAND_METHOD, "subject": ["call-1", ""], "block": {"request_id": "r-1"}}
    cards = {"cards": [card | spoilt]}
    rewrite(second, lambda packed: packed | {"runner": packed["runner"] | cards})
    await second.start()
    await second.caught_up()
    assert second.shown()["turn"] == turn
    assert second.told("turn_started", "approval") == []


async def test_a_message_waits_for_a_thread_whose_turn_was_not_left(codex: CodexMachine) -> None:
    """It has one all the same, and a message is not to start another beside it."""
    first = await codex.at_work()
    await first.stop()
    second = codex.next_client()
    rewrite(second, lambda packed: packed | {"turn": None})
    codex.daemon.errors["thread/resume"] = CLOSING
    await second.start()
    assert (await second.send("m-2", "and the docs"))["accepted"] == "queued"
    assert len(codex.daemon.sent("turn/start")) == 1


# ------------------------------------------------------------ how far an item was told


def run(output: str) -> dict[str, Any]:
    return command("call-1", "pytest") | {"aggregatedOutput": output}


def told_again(known: str, latest: str) -> list[str]:
    """What goes out of a command's output when it is told again, after so much of it was known."""
    last = CodexTranslator(cwd="/repo")
    last.item(command("call-1", "pytest"), completed=False)
    last.notification("item/commandExecution/outputDelta", {"itemId": "call-1", "delta": known})
    translator = CodexTranslator(cwd="/repo")
    translator.go_on_with("call-1", last.begun("call-1"))
    return [emit.fields["output"] for emit in translator.again(run(latest))]


def test_an_output_goes_on_where_it_was_known_to() -> None:
    assert told_again("one\n", "one\ntwo\n") == ["one\ntwo\n"]
    assert told_again("one\n", "one\n") == []
    assert told_again("", "one\n") == ["one\n"]


def test_an_output_given_by_its_end_alone_is_joined_to_what_is_known() -> None:
    """Codex gives the latest 20,000 characters of a long one."""
    lines = "".join(f"line {number}\n" for number in range(4_000))
    known, latest = lines[:30_000], lines[-20_000:]
    assert told_again(known, latest) == [lines]
    assert told_again("line 1\n", latest) == ["line 1\n" + latest]


def test_an_item_too_long_to_leave_comes_whole_when_it_is_told_again() -> None:
    """A patch under way is what its approval shows, whichever client puts that up."""
    change = {"path": "a.txt", "kind": {"type": "add"}, "diff": "+" + "x" * MAX_LEFT_CHARS}
    item = {"type": "fileChange", "id": "patch-1", "status": "inProgress", "changes": [change]}
    last = CodexTranslator(cwd="/repo")
    last.item(item, completed=False)
    begun = last.begun("patch-1")
    assert begun.item is None
    translator = CodexTranslator(cwd="/repo")
    translator.go_on_with("patch-1", begun)
    assert translator.pending_change("patch-1") == {}
    assert translator.again(item) == []
    assert translator.pending_change("patch-1") == last.pending_change("patch-1") != {}


def test_no_more_items_are_remembered_than_a_look_back_needs() -> None:
    standing = Standing()
    for number in range(200):
        standing.begins(f"running-{number}")
        standing.ends(f"over-{number}")
    assert len(standing.under_way) == UNDER_WAY and standing.under_way[-1] == "running-199"
    assert len(standing.ended) == ENDED and standing.ended[-1] == "over-199"


# ------------------------------------------------------------ whose process Codex is


@pytest.mark.parametrize(
    ("ours", "theirs", "outlives"),
    [
        pytest.param("0::/app.slice/rc.service\n", "0::/app.slice/rc.service\n", False, id="same"),
        pytest.param("0::/app.slice/rc.service\n", "0::/app.slice/rc.service/x\n", False, id="in"),
        pytest.param("0::/app.slice/rc.service\n", "0::/app.slice/rc.service2\n", True, id="like"),
        pytest.param("0::/app.slice/rc.service\n", "0::/user.slice/tmux\n", True, id="terminal"),
        pytest.param("0::/\n", "0::/\n", True, id="no service"),
        pytest.param(
            "5:cpu:/\n1:name=systemd:/rc.service\n0::/\n",
            "5:cpu:/\n1:name=systemd:/rc.service\n0::/\n",
            False,
            id="older hierarchy",
        ),
        pytest.param("0::/rc.service\n", None, False, id="unknown"),
        pytest.param("0::/rc.service\n", "nonsense\n", False, id="unreadable"),
    ],
)
def test_a_server_ends_with_the_service_that_started_it(
    tmp_path: Path, ours: str, theirs: str | None, outlives: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("os.getpid", lambda: 10)
    for pid, group in ((10, ours), (20, theirs)):
        (tmp_path / str(pid)).mkdir()
        if group is not None:
            (tmp_path / str(pid) / "cgroup").write_text(group, encoding="utf-8")
    assert outside_our_group(20, tmp_path) is outlives


def test_a_server_in_another_container_has_no_pid_here(tmp_path: Path) -> None:
    assert outside_our_group(0, tmp_path)


async def test_linux_names_the_process_behind_the_socket(codex: CodexMachine) -> None:
    """It is this very one here, where the stand-in lives. Other systems end no group."""
    client = await codex.client()
    connection = client.service.client._connection
    assert connection is not None
    alone = outside_our_group(os.getpid()) if sys.platform == "linux" else True
    assert goes_on_without_us(connection) is alone


# ------------------------------------------------------------ what Codex can tell of a thread


@pytest.mark.parametrize(
    ("mode", "held_back"),
    [
        pytest.param("paginated", 0, id="listed"),
        pytest.param("legacy", 1, id="older history"),
        pytest.param(None, 1, id="older Codex"),
    ],
)
async def test_an_update_waits_for_a_turn_that_codex_does_not_list(
    codex: CodexMachine, mode: str | None, held_back: int
) -> None:
    """The next client could not ask for what was said in it meanwhile, which would be lost."""
    codex.thread.history_mode = mode
    client = await codex.at_work()
    sessions = client.hub.entries.values()
    assert busy_sessions(sessions) == held_back
    await codex.thread.ends()
    await settle(lambda: client.shown()["state"] == "idle")
    assert busy_sessions(sessions) == 0


@pytest.mark.parametrize("mode", ["paginated", "legacy"])
async def test_it_is_known_of_a_new_thread_at_once(
    codex: CodexMachine, tmp_path: Path, mode: str
) -> None:
    client = await codex.client()
    made = {"id": "t-made", "historyMode": mode}
    codex.daemon.replies["thread/start"] = {"thread": made}
    await client.hub.create({"agent": "codex", "cwd": str(tmp_path)})
    assert outlives(client.hub.entry("t-made").runner) is (mode == "paginated")


# ------------------------------------------------------------ until Codex is reached


async def test_no_second_codex_is_started_beside_the_turn(codex: CodexMachine) -> None:
    """The shared app-server has it, even while nobody can reach that."""
    first = await codex.at_work()
    await first.stop()
    second = codex.next_client()
    await second.load()
    entry = second.hub.entry(THREAD)
    assert entry.carried is not None and not second.service.ready
    (info,) = agents()

    async def nothing(*_: Any) -> None:
        return None

    spec = RunnerSpec(
        entry=entry,
        info=info,
        resume=THREAD,
        codex_daemon=second.service,
        on_turn_end=nothing,
        on_session_id=nothing,
    )
    with pytest.raises(AgentStarting):
        await plugin.build_runner(spec)
