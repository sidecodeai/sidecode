"""Amendment A72: a session whose terminal is gone closes, whichever agent was in it.

Close answered `unsupported` for one, as if it could not tell which process to end, when there was
none left to end. What a complete look does not find is gone, and the session is filed. A look that
could not be completed says nothing (`conflict`), and a process that may be in the session, and that
the device cannot tell from another, still keeps it from closing (`unsupported`). Not so with Codex
on the shared daemon: which of its windows a Close ends is in `test_close_codex_windows.py`.
"""

from __future__ import annotations

import asyncio
import json
import signal
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from rc_client import procscan
from rc_client.agents.claude import holders, transcripts
from rc_client.agents.claude.holders import Holder, HolderScan
from rc_client.agents.codex.daemon import service as service_module
from rc_client.agents.codex.daemon.service import CodexDaemonService
from rc_client.agents.codex.daemon.session import CodexDaemonSession
from rc_client.channel.shim import CHANNEL_FLAG, CHANNEL_VALUE
from rc_client.errors import RcError
from rc_client.models import AgentInfo, Choice, Session, now_ms
from rc_client.procscan import Proc, Writers
from rc_client.sessions.attach import SessionStart
from rc_client.sessions.hub import SessionEntry
from tests.close_helpers import machine, only_own_processes, signals_sent
from tests.test_close_terminal import (
    Bridge,
    Built,
    Tuis,
    attached,
    claude,
    cli,
    closes_terminals,
    standing_in,
    stop,
)
from tests.test_codex_daemon_sessions import THREAD, Harness, harness, started, thread_row
from tests.test_grok_runner import wait_for
from tests.test_grok_service import SESSION as GROK_SESSION
from tests.test_grok_service import build, home, leader_peer, register, unregister
from tests.test_live_records import record, write
from tests.test_pi_extension import Bench, bench, connect, settle

__all__ = ["bench", "harness", "home", "only_own_processes"]

CLOSE = {"session_id": "s-1", "archived": True}
FILED = (True, "none", "stopped")


def state_of(session: dict[str, Any]) -> tuple[bool, str, str]:
    return session["archived"], session["control"], session["state"]


@pytest.fixture
async def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Built]:
    monkeypatch.setattr(transcripts, "find_transcript", lambda session_id: None)
    codex = AgentInfo(
        agent="codex",
        available=True,
        path="/bin/codex",
        models=[Choice("default", "Default")],
        capabilities=["close_terminal"],
    )
    made = Built(tmp_path, [*claude(), codex])
    yield made
    await made.hub.close()
    made.registry.close()


@pytest.fixture
async def process() -> AsyncIterator[asyncio.subprocess.Process]:
    """The CLI a terminal runs, where a test has one."""
    running = await cli()
    yield running
    await stop(running)


def row(
    built: Built, session_id: str = "s-1", *, agent: str = "claude", holder: Holder | None = None
) -> SessionEntry:
    """A row that says a terminal holds the session, and which process the last scan found in it."""
    entry = built.hub.register_mirrored(
        Session(
            session_id=session_id,
            device_id="dev-1",
            agent=agent,
            cwd="/repo",
            state="readonly",
            origin="terminal",
            control="terminal",
        )
    )
    if holder is not None:
        entry.holder_pid, entry.holder_identity = holder.pid, holder.identity
    return entry


async def refused(built: Built) -> str:
    before = len(built.frames)
    with pytest.raises(RcError) as refusal:
        await built.hub.archive(CLOSE)
    assert built.frames[before:] == [], "a close that is refused publishes nothing"
    assert built.hub.entry("s-1").session.archived is False
    return str(refusal.value.code)


# -------------------------------------------------------------------- claude


def holder(pid: int, session_id: str | None = None, cwd: str = "/repo") -> Holder:
    return Holder(pid=pid, identity=(pid, "s"), session_id=session_id, cwd=cwd)


def terminals(monkeypatch: pytest.MonkeyPatch, *found: Holder, complete: bool = True) -> None:
    """The Claude Code CLIs a fresh look at the terminals finds."""

    async def scan(exclude_pids: set[int] | None = None, *, cwds: bool = True) -> HolderScan:
        seen = [one if cwds else replace(one, cwd=None) for one in found]
        return HolderScan(holders=seen, complete=complete)

    monkeypatch.setattr(holders, "scan_holders", scan)


@pytest.mark.parametrize(
    ("known", "found"),
    [
        # The device never knew which process had the session, and none can have it.
        (None, []),
        (None, [holder(90, cwd="/elsewhere")]),
        (None, [holder(90, "s-2")]),
        # The one that had it has gone, with others left in the directory or none.
        (holder(80), []),
        (holder(80), [holder(90)]),
        # It is still there, and in another session by now.
        (holder(80), [holder(80, "s-2")]),
        # Its pid is another CLI's.
        (holder(80), [replace(holder(80), identity=(80, "later"))]),
    ],
)
async def test_a_claude_session_no_terminal_is_in_closes_with_nothing_ended(
    built: Built, monkeypatch: pytest.MonkeyPatch, known: Holder | None, found: list[Holder]
) -> None:
    row(built, holder=known)
    terminals(monkeypatch, *found)
    sent = signals_sent(monkeypatch)
    before = len(built.summaries())
    result = await built.hub.archive(CLOSE)
    assert state_of(result["session"]) == FILED
    assert sent == []
    assert [state_of(summary) for summary in built.summaries()[before:]] == [FILED]


async def test_a_look_that_was_not_completed_never_says_the_terminal_is_gone(
    built: Built, monkeypatch: pytest.MonkeyPatch
) -> None:
    row(built)
    terminals(monkeypatch, complete=False)
    assert await refused(built) == "conflict"


async def test_a_cli_nobody_can_name_may_be_the_one_in_the_session(
    built: Built, monkeypatch: pytest.MonkeyPatch
) -> None:
    row(built)
    terminals(monkeypatch, holder(90))
    assert await refused(built) == "unsupported"
    # Once it is known to be another session's, nothing is left in this one.
    row(built, "s-2", holder=holder(90))
    assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED


async def test_a_cli_a_fresh_look_names_is_ended_though_the_device_never_knew_it(
    built: Built, process: asyncio.subprocess.Process, monkeypatch: pytest.MonkeyPatch
) -> None:
    row(built)
    terminals(monkeypatch, holder(process.pid, "s-1"), holder(process.pid + 1))
    machine(monkeypatch, [standing_in(process, "claude")])
    sent = signals_sent(monkeypatch)
    assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
    assert sent == [(process.pid, signal.SIGTERM)]


@pytest.mark.parametrize(
    ("other", "ends"),
    [
        ({}, False),
        ({"updated_at": 1000}, True),
        ({"cwd": "/elsewhere"}, True),
        ({"agent": "codex"}, True),
        # That one is in a CLI of its own.
        ({"control": "shared"}, True),
        # Putting it in the Archive was the last that happened to it.
        ({"archived": True}, True),
    ],
)
async def test_a_cli_only_its_directory_tells_of_is_in_the_session_last_used_there(
    built: Built,
    process: asyncio.subprocess.Process,
    monkeypatch: pytest.MonkeyPatch,
    other: dict[str, Any],
    ends: bool,
) -> None:
    """The scan paired it with this session before there was the `other`, used after it."""
    row(built, holder=holder(process.pid)).session.updated_at = 2000
    beside = row(built, "s-2").session
    for name, value in {"control": "none", "updated_at": 3000, **other}.items():
        setattr(beside, name, value)
    terminals(monkeypatch, holder(process.pid))
    machine(monkeypatch, [standing_in(process, "claude")])
    sent = signals_sent(monkeypatch)
    if ends:
        assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
        assert sent == [(process.pid, signal.SIGTERM)]
    else:
        assert await refused(built) == "unsupported"
        assert sent == []


@pytest.mark.parametrize("bridged", [False, True])
@pytest.mark.parametrize("used", [False, True])
async def test_a_terminal_that_closed_beside_a_cli_nobody_can_name_was_not_its(
    built: Built,
    process: asyncio.subprocess.Process,
    monkeypatch: pytest.MonkeyPatch,
    bridged: bool,
    used: bool,
) -> None:
    """Two terminals in one directory, the later one closed. That moved its session in the list as
    a message would have, and only one that really came since says the CLI is in there."""
    row(built, holder=holder(process.pid)).session.updated_at = 2000
    beside = row(built, "s-2")
    if bridged:
        bridge = Bridge(process.pid)
        await built.hub.shared.registered(beside, bridge)
        await built.hub.shared.closed(beside, bridge, "none")
    else:
        await built.hub.terminal_holds(beside, False)
    beside.session.updated_at += used
    terminals(monkeypatch, holder(process.pid))
    machine(monkeypatch, [standing_in(process, "claude")])
    sent = signals_sent(monkeypatch)
    if used:
        assert await refused(built) == "unsupported"
        assert sent == []
    else:
        assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
        assert sent == [(process.pid, signal.SIGTERM)]


async def test_a_cli_whose_bridge_was_in_the_session_is_no_guess(
    built: Built, process: asyncio.subprocess.Process, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bridge has gone and has not dialled again yet; the scan keeps the two together."""
    known = replace(holder(process.pid), attachable=True)
    row(built, holder=known).session.updated_at = 2000
    row(built, "s-2").session.control = "none"
    terminals(monkeypatch, known)
    machine(monkeypatch, [standing_in(process, f"claude {CHANNEL_FLAG} {CHANNEL_VALUE}")])
    sent = signals_sent(monkeypatch)
    assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
    assert sent == [(process.pid, signal.SIGTERM)]


@pytest.mark.parametrize(
    ("flags", "entrypoint", "ends"),
    [
        # The device's shim starts a CLI with its channel only at a terminal.
        (f" {CHANNEL_FLAG} {CHANNEL_VALUE}", None, True),
        ("", "cli", True),
        # The words of its prompt, and not the name of a process Claude Code starts for itself.
        (" fix the mcp server", "cli", True),
        # Nothing says that this one ever had a terminal.
        ("", None, False),
        # An IDE runs this one in a panel, whatever its command line says.
        (f" {CHANNEL_FLAG} {CHANNEL_VALUE}", "claude-vscode", False),
    ],
)
async def test_a_cli_whose_terminal_is_gone_is_ended_when_it_was_started_at_one(
    built: Built,
    process: asyncio.subprocess.Process,
    monkeypatch: pytest.MonkeyPatch,
    flags: str,
    entrypoint: str | None,
    ends: bool,
) -> None:
    await attached(built, process.pid)
    if entrypoint is not None:
        write(
            process.pid,
            record(pid=process.pid, sessionId="s-1", procStart="s", entrypoint=entrypoint),
        )
    machine(monkeypatch, [replace(standing_in(process, f"claude{flags}"), has_tty=False)])
    sent = signals_sent(monkeypatch)
    if ends:
        assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
        assert sent == [(process.pid, signal.SIGTERM)]
    else:
        assert await refused(built) == "unsupported"
        assert sent == []


@pytest.mark.parametrize("ended", [True, False])
async def test_a_cli_whose_owner_cannot_be_read_has_ended_or_is_asked_about_again(
    built: Built,
    process: asyncio.subprocess.Process,
    monkeypatch: pytest.MonkeyPatch,
    ended: bool,
) -> None:
    """The look at the processes, a moment before, still found it there."""
    await attached(built, process.pid)
    machine(monkeypatch, [standing_in(process, "claude")])
    monkeypatch.setattr(procscan, "process_uid", lambda pid: None)
    if ended:
        await stop(process)
        assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
    else:
        sent = signals_sent(monkeypatch)
        assert await refused(built) == "conflict"
        assert sent == []


@pytest.mark.parametrize(
    ("hook", "ends"),
    [
        # One with no hook of the device's goes on to another session without a word.
        (None, False),
        (-1, False),
        # The hook spoke last, and the record names the session the CLI came from.
        (1, True),
    ],
)
async def test_a_cli_that_works_in_another_session_by_now_is_not_ended_for_this_one(
    built: Built,
    process: asyncio.subprocess.Process,
    monkeypatch: pytest.MonkeyPatch,
    hook: int | None,
    ends: bool,
) -> None:
    """Its bridge is still in this one. `hook` says when a hook put it here: so many milliseconds
    after its record was written."""
    await attached(built, process.pid)
    written = now_ms()
    write(process.pid, record(pid=process.pid, sessionId="s-2", procStart="s", updatedAt=written))
    if hook is not None:
        here = SessionStart("s-1", "/repo", process.pid, "resume", "")
        built.hub.bindings.remember(here, "s", written + hook)
    machine(monkeypatch, [standing_in(process, "claude")])
    sent = signals_sent(monkeypatch)
    assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
    assert sent == ([(process.pid, signal.SIGTERM)] if ends else [])


async def test_what_a_hook_said_of_an_earlier_process_with_that_pid_says_nothing_of_this_one(
    built: Built, process: asyncio.subprocess.Process, monkeypatch: pytest.MonkeyPatch
) -> None:
    await attached(built, process.pid)
    built.hub.bindings.remember(SessionStart("s-2", "/repo", process.pid, "resume", ""), "earlier")
    machine(monkeypatch, [standing_in(process, "claude")])
    sent = signals_sent(monkeypatch)
    assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
    assert sent == [(process.pid, signal.SIGTERM)]


# --------------------------------------------------- codex, on the shared daemon

ONE = (Proc(4100, 1, "s", "codex"),)
TWO = (*ONE, Proc(4200, 1, "s", "codex"))


async def shared_thread(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, **row: Any
) -> SessionEntry:
    """A thread a terminal started, which the device still holds to be in that terminal."""
    closes_terminals(harness.hub, monkeypatch)
    await started(harness, loaded=[THREAD], row=thread_row(**row))
    entry = harness.hub.entry(THREAD)
    assert (entry.session.origin, str(entry.session.control)) == ("terminal", "shared")
    return entry


async def test_a_codex_thread_whose_tui_is_gone_closes_and_stays_in_codex(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    tuis = Tuis(monkeypatch, Path("/repo"))
    result = await harness.hub.archive({"session_id": THREAD, "archived": True})
    assert state_of(result["session"]) == FILED
    assert tuis.signalled == []
    asked = [method for method, _ in harness.daemon.calls]
    assert "thread/unsubscribe" in asked
    assert "thread/archive" not in asked


async def test_a_tui_in_another_directory_is_no_reason_to_keep_a_thread_open(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    tuis = Tuis(monkeypatch, Path("/elsewhere"), Proc(4100, 1, "s", "codex"))
    result = await harness.hub.archive({"session_id": THREAD, "archived": True})
    assert state_of(result["session"]) == FILED
    assert tuis.signalled == []


@pytest.mark.parametrize(
    ("where", "windows"),
    [
        # `/resume` inside a TUI puts it in a thread of another directory, which nothing tells of.
        ("/elsewhere", ONE),
        # Nobody can tell which of two it is.
        ("/repo", TWO),
    ],
)
async def test_a_thread_filed_while_its_tui_runs_on_is_back_when_it_speaks_there(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, where: str, windows: tuple[Proc, ...]
) -> None:
    monkeypatch.setattr(service_module, "CLOSING_GRACE_S", 0.0)
    entry = await shared_thread(harness, monkeypatch)
    Tuis(monkeypatch, Path(where), *windows)
    await harness.hub.archive({"session_id": THREAD, "archived": True})
    await harness.daemon.notify(
        "turn/started", {"threadId": THREAD, "turn": {"id": "turn-9", "status": "inProgress"}}
    )
    await wait_for(lambda: not entry.session.archived)
    assert state_of(entry.session.to_dict()) == (False, "shared", "running")


async def test_a_thread_of_an_unknown_directory_closes_with_nothing_ended(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = await shared_thread(harness, monkeypatch)
    entry.session.cwd = ""
    tuis = Tuis(monkeypatch, Path("/elsewhere"), Proc(4100, 1, "s", "codex"))
    result = await harness.hub.archive({"session_id": THREAD, "archived": True})
    assert state_of(result["session"]) == FILED
    assert tuis.signalled == []


@pytest.mark.parametrize("windows", [(), TWO])
async def test_a_running_turn_is_stopped_first_though_no_tui_is_ended(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, windows: tuple[Proc, ...]
) -> None:
    """The turn runs in the shared daemon, which goes on with it when the TUI has gone."""
    entry = await shared_thread(harness, monkeypatch)
    tuis = Tuis(monkeypatch, Path("/repo"), *windows)
    await harness.daemon.notify("turn/started", {"threadId": THREAD, "turn": {"id": "turn-9"}})
    runner = entry.runner
    assert isinstance(runner, CodexDaemonSession)
    await wait_for(lambda: runner.busy)
    closing = asyncio.create_task(harness.hub.archive({"session_id": THREAD, "archived": True}))
    await harness.daemon.wait_for_call("turn/interrupt")
    await harness.daemon.notify(
        "turn/completed",
        {"threadId": THREAD, "turn": {"id": "turn-9", "status": "interrupted"}},
    )
    assert state_of((await closing)["session"]) == FILED
    assert tuis.signalled == []
    asked = [method for method, _ in harness.daemon.calls]
    assert asked.index("turn/interrupt") < asked.index("thread/unsubscribe")


# ------------------------------------------------- codex, with its own app-server

ROLLOUT = "/codex/sessions/rollout-1.jsonl"


def writers(monkeypatch: pytest.MonkeyPatch, *procs: Proc, complete: bool = True) -> None:
    """The processes writing the thread's rollout now."""

    async def scan(names: frozenset[str]) -> Writers:
        return Writers(by_path={ROLLOUT: procs} if procs else {}, complete=complete)

    monkeypatch.setattr(procscan, "file_writers", scan)


async def test_a_codex_thread_nobody_writes_any_more_closes_with_nothing_ended(
    built: Built, process: asyncio.subprocess.Process, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The process the last scan found is in another thread now, and writes that one's rollout."""
    was = holder(process.pid)
    row(built, agent="codex", holder=was).transcript = ROLLOUT
    writers(monkeypatch)
    machine(monkeypatch, [standing_in(process, "codex")])
    sent = signals_sent(monkeypatch)
    assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
    assert sent == []


async def test_the_codex_that_writes_the_rollout_now_is_the_one_ended(
    built: Built, process: asyncio.subprocess.Process, monkeypatch: pytest.MonkeyPatch
) -> None:
    row(built, agent="codex").transcript = ROLLOUT
    tui = standing_in(process, "codex")
    writers(monkeypatch, tui)
    machine(monkeypatch, [tui])
    sent = signals_sent(monkeypatch)
    assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
    assert sent == [(process.pid, signal.SIGTERM)]


async def test_the_shared_daemon_is_no_second_writer(
    built: Built, process: asyncio.subprocess.Process, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It can have the rollout open as well as the TUI whose own app-server the thread is in."""
    built.hub.codex_daemon = cast(CodexDaemonService, SimpleNamespace(ready=True))
    row(built, agent="codex").transcript = ROLLOUT
    tui = standing_in(process, "codex")
    writers(monkeypatch, tui, Proc(90, 1, "s", "codex app-server --listen unix://", has_tty=False))
    machine(monkeypatch, [tui])
    sent = signals_sent(monkeypatch)
    assert state_of((await built.hub.archive(CLOSE))["session"]) == FILED
    assert sent == [(process.pid, signal.SIGTERM)]


@pytest.mark.parametrize(
    ("found", "complete", "code"),
    [
        ([], False, "conflict"),
        ([Proc(90, 1, "s", "codex"), Proc(91, 1, "s", "codex")], True, "unsupported"),
        # A service writes it, which no terminal has ever run.
        ([Proc(90, 1, "s", "codex app-server", has_tty=False)], True, "unsupported"),
    ],
)
async def test_a_rollout_somebody_may_write_keeps_a_codex_thread_open(
    built: Built,
    monkeypatch: pytest.MonkeyPatch,
    found: list[Proc],
    complete: bool,
    code: str,
) -> None:
    row(built, agent="codex", holder=holder(90)).transcript = ROLLOUT
    writers(monkeypatch, *found, complete=complete)
    machine(monkeypatch, found)
    assert await refused(built) == code


# ---------------------------------------------------------------------- grok


def lists(home: Path, *pids: int) -> None:
    """What Grok's own registry says of the session, one entry for each pid."""
    entries = [{"session_id": GROK_SESSION, "pid": pid, "cwd": "/repo"} for pid in pids]
    (home / "active_sessions.json").write_text(json.dumps(entries), encoding="utf-8")


async def close_grok(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Close a Grok session a terminal holds with no leader behind it."""
    hub, _, _ = build(tmp_path)
    closes_terminals(hub, monkeypatch)
    hub.register_mirrored(
        Session(
            session_id=GROK_SESSION,
            device_id="d1",
            agent="grok",
            cwd="/repo",
            state="readonly",
            origin="terminal",
            control="terminal",
        )
    )
    result = await hub.archive({"session_id": GROK_SESSION, "archived": True})
    session: dict[str, Any] = result["session"]
    return session


async def test_a_grok_session_its_registry_no_longer_lists_closes(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lists(home)
    assert state_of(await close_grok(home, tmp_path, monkeypatch)) == FILED


async def test_a_grok_that_ended_without_leaving_its_registry_is_gone_all_the_same(
    home: Path,
    tmp_path: Path,
    process: asyncio.subprocess.Process,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await stop(process)
    lists(home, process.pid)
    assert state_of(await close_grok(home, tmp_path, monkeypatch)) == FILED


@pytest.mark.parametrize("registry", [None, "{", "7"])
async def test_a_grok_registry_that_cannot_be_read_never_says_the_tui_is_gone(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, registry: str | None
) -> None:
    if registry is not None:
        (home / "active_sessions.json").write_text(registry, encoding="utf-8")
    with pytest.raises(RcError) as refusal:
        await close_grok(home, tmp_path, monkeypatch)
    assert refusal.value.code == "conflict"


@pytest.mark.parametrize("registry", ["two that run", "no pid", "the id alone"])
async def test_a_grok_registry_that_does_not_say_which_process_it_is_ends_none(
    home: Path,
    tmp_path: Path,
    process: asyncio.subprocess.Process,
    monkeypatch: pytest.MonkeyPatch,
    registry: str,
) -> None:
    other = await cli()
    try:
        if registry == "the id alone":
            (home / "active_sessions.json").write_text(json.dumps([GROK_SESSION]), "utf-8")
        else:
            lists(home, *((process.pid, other.pid) if registry == "two that run" else (0,)))
        sent = signals_sent(monkeypatch)
        with pytest.raises(RcError) as refusal:
            await close_grok(home, tmp_path, monkeypatch)
        assert refusal.value.code == "unsupported"
        assert sent == []
    finally:
        await stop(other)


async def test_a_grok_session_the_leader_kept_is_unloaded_when_its_tui_has_gone(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Between two looks of the device the row still says that a terminal is in it."""
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, _, service = build(tmp_path)
    closes_terminals(hub, monkeypatch)
    try:
        await service.tick(binary)
        assert str(hub.entries[GROK_SESSION].session.control) == "shared"
        unregister(home)
        result = await hub.archive({"session_id": GROK_SESSION, "archived": True})
        assert state_of(result["session"]) == FILED
        assert "session/close" in peer.methods()
    finally:
        await service.stop()


# ------------------------------------------------------------------------ pi


async def pi_left_over(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, pid: int
) -> tuple[SessionEntry, dict[str, Any]]:
    """A row a close that failed left behind: its pi's extension went away during that close."""
    closes_terminals(bench.hub, monkeypatch)
    extension = await connect(bench)
    await extension.hello(pid=pid)
    await settle()
    entry: SessionEntry = bench.entry()
    entry.ending = True
    await bench.service.link_closed(bench.runner().link)
    entry.ending = False
    assert (entry.runner, str(entry.session.control)) == (None, "shared")
    return entry, {"session_id": entry.session.session_id, "archived": True}


async def test_a_pi_that_went_during_a_close_that_failed_can_be_closed_after_all(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, process: asyncio.subprocess.Process
) -> None:
    _, close = await pi_left_over(bench, monkeypatch, process.pid)
    machine(monkeypatch, [])
    sent = signals_sent(monkeypatch)
    assert state_of((await bench.hub.archive(close))["session"]) == FILED
    assert sent == []


async def test_a_pi_whose_extension_went_and_that_runs_on_is_ended_by_its_pid(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, process: asyncio.subprocess.Process
) -> None:
    _, close = await pi_left_over(bench, monkeypatch, process.pid)
    machine(monkeypatch, [standing_in(process, "pi")])
    sent = signals_sent(monkeypatch)
    assert state_of((await bench.hub.archive(close))["session"]) == FILED
    assert sent == [(process.pid, signal.SIGTERM)]
