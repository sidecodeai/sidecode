"""Amendment A72: the sessions Claude Code keeps running in the background when a window closes.

Claude Code moves a session under a supervisor of its own when its terminal goes, with the device's
bridge inside it. A window that was opened and closed again left an untitled row in every app that
way, with nothing in it and no way to close it. Nothing is announced now until somebody uses such a
session, and Close stops one the way Claude Code itself does.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from rc_client import helper_process
from rc_client.agents.claude import runtime, transcripts
from rc_client.errors import RcError
from rc_client.helper_process import Finished
from rc_client.procscan import Proc
from rc_client.sessions import ending
from rc_client.sessions import hub as hub_module
from rc_client.sessions.attach import TurnHook
from rc_client.sessions.hub import SessionEntry
from tests.close_helpers import machine, only_own_processes, signals_sent
from tests.test_close_terminal import Built, Terminal, attached, claude, cli, standing_in, stop
from tests.test_live_records import (
    JOB,
    STARTED,
    TICKS,
    bridge_in,
    fake_processes,
    record,
    write,
)
from tests.test_session_start import TERMINAL_PID, FakeAttachment, Harness, no_holder
from tests.test_shared_control import FakeHookQuestion
from tests.test_terminal_bindings import Processes, run_of

__all__ = ["only_own_processes"]

SESSION = "bg-1"
COMMAND = "claude bg-spare --bg-spare /tmp/x.sock"


def in_background(session_id: str = SESSION, pid: int = TERMINAL_PID, **changes: Any) -> None:
    """Claude Code's own record of a session it runs in the background."""
    fields = {"procStart": STARTED, "kind": "bg", "jobId": JOB, **changes}
    write(pid, record(pid=pid, sessionId=session_id, **fields))


class Bench:
    """A device run, and the sessions that have a conversation by now."""

    def __init__(self, tmp_path: Path) -> None:
        self.processes = Processes()
        self.run: Harness = run_of(tmp_path, self.processes)
        self.hub = self.run.hub
        self.used: set[str] = set()

    async def bridge(
        self, session_id: str = SESSION, pid: int = TERMINAL_PID, job_id: str = ""
    ) -> FakeAttachment:
        """A bridge that registers, and the job that its environment names."""
        attachment = FakeAttachment(session_id, pid=pid)
        attachment.job_id = job_id
        await self.hub.attach_registered(attachment)
        return attachment

    def attached_to(self, session_id: str) -> object:
        entry = self.hub.entries.get(session_id)
        return entry.shared.attachment if entry is not None and entry.shared is not None else None


@pytest.fixture
async def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Bench]:
    monkeypatch.setattr(hub_module, "EXIT_SETTLE", 0.0)
    made = Bench(tmp_path)

    def transcript(session_id: str) -> Path | None:
        return Path(f"/t/{session_id}.jsonl") if session_id in made.used else None

    monkeypatch.setattr(transcripts, "find_transcript", transcript)
    no_holder(made.run, monkeypatch)
    yield made
    made.run.close()


@pytest.fixture
def linux(bench: Bench) -> Bench:
    """The same on Linux, where a process's start time cannot be set against its record's."""
    bench.processes.starts[TERMINAL_PID] = TICKS
    return bench


# ------------------------------------------------------------- before anybody uses it


async def test_a_background_session_nobody_has_used_is_announced_to_nobody(bench: Bench) -> None:
    in_background()
    bridge = await bench.bridge()
    await bench.hub.sweep_ghosts()
    assert bench.hub.entries == {}
    assert bench.run.frames == []
    # Its bridge is kept, and not turned away: it would only dial again.
    assert bridge.reachable


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "interactive", "jobId": None},
        # A record that does not say all of it is an ordinary session's.
        {"kind": None},
        {"jobId": None},
        {"jobId": "--all"},
        {"kind": "interactive"},
        # And so is one that was written for another process.
        {"procStart": "Wed Oct 28 01:02:03 2026"},
    ],
)
async def test_any_other_session_is_announced_the_moment_its_bridge_registers(
    bench: Bench, changes: dict[str, Any]
) -> None:
    in_background(**changes)
    bridge = await bench.bridge()
    await bench.hub.sweep_ghosts()
    assert bench.attached_to(SESSION) is bridge


async def test_a_session_with_a_conversation_goes_on_in_the_background_as_before(
    bench: Bench,
) -> None:
    bench.used.add(SESSION)
    in_background()
    bridge = await bench.bridge()
    assert bench.attached_to(SESSION) is bridge


async def test_a_row_an_earlier_run_stored_for_one_is_removed(
    bench: Bench,
) -> None:
    bench.run.seed(SESSION)
    in_background()
    bridge = await bench.bridge()
    await bench.hub.sweep_ghosts()
    assert bench.hub.entries == {}
    assert bench.run.removed() == [SESSION]
    assert bridge.reachable


async def test_one_announced_before_its_record_was_written_is_taken_back(bench: Bench) -> None:
    """Claude Code may start its MCP servers before it writes what it is itself."""
    early = await bench.bridge()
    assert bench.attached_to(SESSION) is early
    in_background()
    await bench.hub.sweep_ghosts()
    assert bench.hub.entries == {}
    assert bench.run.removed() == [SESSION]
    # Its bridge closes with the row, and dials again.
    assert not early.reachable
    await bench.hub.attach_closed(early)
    again = await bench.bridge()
    await bench.hub.sweep_ghosts()
    assert bench.hub.entries == {}
    assert again.reachable


async def test_one_taken_back_and_then_used_is_still_there_on_the_next_link(bench: Bench) -> None:
    """The gateway is told of a removal again on every new link, and this one is no longer true."""
    early = await bench.bridge()
    in_background()
    await bench.hub.sweep_ghosts()
    await bench.hub.attach_closed(early)
    again = await bench.bridge()
    bench.used.add(SESSION)
    await bench.hub.sweep_ghosts()
    assert bench.attached_to(SESSION) is again
    bench.hub.snapshot()  # the `hello` of a new link
    await bench.hub.sweep_ghosts()
    assert bench.run.removed() == [SESSION]


async def test_a_scan_cut_off_while_it_takes_one_back_leaves_its_bridge_open_nowhere(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    early = await bench.bridge()
    in_background()
    begun = asyncio.Event()

    async def never(entry: SessionEntry) -> None:
        # Where letting go of the bridge is cut off: no session has it, and it is still open.
        entry.shared = None
        begun.set()
        await asyncio.Event().wait()

    with monkeypatch.context() as patched:
        patched.setattr(bench.hub.shared, "forget", never)
        sweep = asyncio.create_task(bench.hub.sweep_ghosts())
        await asyncio.wait_for(begun.wait(), timeout=10)
        sweep.cancel()
        with pytest.raises(asyncio.CancelledError):
            await sweep
    assert not early.reachable
    await bench.hub.attach_closed(early)
    again = await bench.bridge()
    await bench.hub.sweep_ghosts()
    assert (bench.hub.entries, again.reachable) == ({}, True)
    assert bench.run.removed() == [SESSION]


async def test_the_terminal_it_came_from_leaves_nothing_behind(bench: Bench) -> None:
    """Both bridges name the session for a moment, the one of the window that closes first."""
    window = await bench.bridge(pid=50)
    in_background()
    await bench.bridge()
    assert bench.attached_to(SESSION) is window
    await bench.hub.attach_closed(window)
    await bench.hub.sweep_ghosts()
    assert bench.hub.entries == {}
    assert bench.run.removed() == [SESSION]


async def test_a_record_that_is_the_process_s_own_outweighs_the_job_its_bridge_names(
    bench: Bench,
) -> None:
    """A CLI in a tmux that was started from a background session has the variable as well."""
    in_background(kind="interactive", jobId=None)
    bridge = await bench.bridge(job_id=JOB)
    await bench.hub.sweep_ghosts()
    assert bench.attached_to(SESSION) is bridge


# ------------------------------------------- where no start time can be checked: Linux


async def test_on_linux_it_is_known_by_the_job_its_bridge_names(linux: Bench) -> None:
    in_background()
    bridge = await linux.bridge(job_id=JOB)
    await linux.hub.sweep_ghosts()
    assert (linux.hub.entries, linux.run.frames, bridge.reachable) == ({}, [], True)
    linux.used.add(SESSION)
    await linux.hub.sweep_ghosts()
    assert linux.attached_to(SESSION) is bridge


async def test_on_linux_one_announced_before_its_record_was_written_is_taken_back(
    linux: Bench,
) -> None:
    early = await linux.bridge(job_id=JOB)
    assert linux.attached_to(SESSION) is early
    in_background()
    await linux.hub.sweep_ghosts()
    assert (linux.hub.entries, linux.run.removed()) == ({}, [SESSION])


async def test_on_linux_its_record_says_which_session_it_is_in(linux: Bench) -> None:
    """After a `/clear` made while the daemon was down, which no hook has told this run of."""
    in_background("cleared-1")
    bridge = await linux.bridge(job_id=JOB)
    linux.used.update({SESSION, "cleared-1"})
    await linux.hub.sweep_ghosts()
    assert list(linux.hub.entries) == ["cleared-1"]
    assert linux.attached_to("cleared-1") is bridge


@pytest.mark.parametrize(
    ("job_id", "changes"),
    [
        # A bridge from before that names no job.
        ("", {}),
        # One of a CLI that only inherited the variable.
        (JOB, {"kind": "interactive", "jobId": None}),
        (JOB, {"jobId": "0d41c7aa"}),
    ],
)
async def test_on_linux_any_other_session_is_announced_the_moment_its_bridge_registers(
    linux: Bench, job_id: str, changes: dict[str, Any]
) -> None:
    in_background(**changes)
    bridge = await linux.bridge(job_id=job_id)
    await linux.hub.sweep_ghosts()
    assert linux.attached_to(SESSION) is bridge


async def test_the_job_its_bridge_names_is_nothing_without_a_record(linux: Bench) -> None:
    bridge = await linux.bridge(job_id=JOB)
    await linux.hub.sweep_ghosts()
    assert linux.attached_to(SESSION) is bridge


# -------------------------------------------------------------- once somebody does


async def test_it_is_announced_with_its_bridge_once_it_has_a_conversation(bench: Bench) -> None:
    in_background()
    bridge = await bench.bridge()
    bench.used.add(SESSION)
    await bench.hub.sweep_ghosts()
    assert bench.attached_to(SESSION) is bridge
    entry = bench.hub.entry(SESSION)
    assert (str(entry.session.control), entry.holder_pid) == ("shared", TERMINAL_PID)
    # From here on it is a session like any other, and goes like one.
    await bench.hub.attach_closed(bridge)
    assert (entry.shared, str(entry.session.control)) == (None, "none")


async def test_a_turn_that_starts_in_it_announces_it_at_once(bench: Bench) -> None:
    in_background()
    bridge = await bench.bridge()
    await bench.hub.attach_turn(TurnHook(SESSION, "prompt", prompt_kind="person"))
    assert bench.attached_to(SESSION) is bridge
    assert str(bench.hub.entry(SESSION).session.state) == "running"
    # Its transcript is not there yet, which does not make it a session nobody uses again.
    await bench.hub.sweep_ghosts()
    assert bench.attached_to(SESSION) is bridge


async def test_a_command_that_may_start_nothing_does_not_announce_it(bench: Bench) -> None:
    in_background()
    await bench.bridge()
    await bench.hub.attach_turn(TurnHook(SESSION, "prompt", prompt_kind="command"))
    assert bench.hub.entries == {}


async def test_what_it_asks_its_person_reaches_the_apps(bench: Bench) -> None:
    """Its first turn's hook can be lost; a question or an approval is asked only once."""
    in_background("asks-1", pid=61)
    in_background("asks-2", pid=62)
    bench.processes.starts.update({61: STARTED, 62: STARTED})
    await bench.bridge("asks-1", pid=61)
    second = await bench.bridge("asks-2", pid=62)
    question = FakeHookQuestion("asks-1")
    await bench.hub.attach_question(question)
    assert question.replies == []
    assert str(bench.hub.entry("asks-1").session.state) == "needs_input"
    await bench.hub.attach_permission_request(
        second,
        {"request_id": "r-1", "tool_name": "Bash", "description": "run", "input_preview": "{}"},
    )
    assert str(bench.hub.entry("asks-2").session.state) == "needs_approval"


async def test_it_follows_its_cli_into_another_session(bench: Bench) -> None:
    in_background()
    bridge = await bench.bridge()
    await bench.run.hook("cleared-1", source="clear")
    bench.used.add(SESSION)
    await bench.hub.sweep_ghosts()
    assert bench.hub.entries == {}, "its CLI is not in that session any more"
    bench.used.add("cleared-1")
    await bench.hub.sweep_ghosts()
    assert list(bench.hub.entries) == ["cleared-1"]
    assert bench.attached_to("cleared-1") is bridge


# ------------------------------------------------------------- the bridge itself


async def test_a_bridge_that_closes_is_forgotten(bench: Bench) -> None:
    in_background()
    bridge = await bench.bridge()
    await bench.hub.attach_closed(bridge)
    bench.used.add(SESSION)
    await bench.hub.sweep_ghosts()
    await bench.hub.attach_turn(TurnHook(SESSION, "prompt", prompt_kind="person"))
    assert bench.hub.entries == {}
    assert bench.run.frames == []


async def test_a_bridge_that_registers_again_takes_the_place_of_the_first(bench: Bench) -> None:
    in_background()
    first = await bench.bridge()
    second = await bench.bridge()
    assert (first.reachable, second.reachable) == (False, True)
    await bench.hub.attach_closed(first)
    bench.used.add(SESSION)
    await bench.hub.sweep_ghosts()
    assert bench.attached_to(SESSION) is second


async def test_a_bridge_that_closes_on_its_way_into_its_session_does_not_stay_in_it(
    bench: Bench,
) -> None:
    in_background()
    bridge = await bench.bridge()
    looked, go_on = asyncio.Event(), asyncio.Event()

    async def slowly(pid: int) -> str | None:
        looked.set()
        await go_on.wait()
        return STARTED

    bench.hub.process_start = slowly
    turn = asyncio.create_task(
        bench.hub.attach_turn(TurnHook(SESSION, "prompt", prompt_kind="person"))
    )
    await asyncio.wait_for(looked.wait(), timeout=10)
    closing = asyncio.create_task(bench.hub.attach_closed(bridge))
    go_on.set()
    await turn
    await asyncio.wait_for(closing, timeout=10)
    assert bench.attached_to(SESSION) is None
    session = bench.hub.entry(SESSION).session
    assert (session.control, session.state, session.turn) == ("none", "idle", None)


async def test_a_bridge_that_closes_on_its_way_is_handed_back_whatever_becomes_of_the_scan(
    bench: Bench,
) -> None:
    """The scan that puts it in its session can be given up before its CLI is known to be gone."""
    in_background()
    bridge = await bench.bridge()
    looked, go_on = asyncio.Event(), asyncio.Event()
    waited_for, over = asyncio.Event(), asyncio.Event()

    async def slowly(pid: int) -> str | None:
        looked.set()
        await go_on.wait()
        return STARTED

    async def ended(pid: int, timeout: float) -> bool:
        waited_for.set()
        await over.wait()
        return True

    bench.hub.process_start, bench.hub.process_ended = slowly, ended
    bench.used.add(SESSION)
    sweep = asyncio.create_task(bench.hub.sweep_ghosts())
    await asyncio.wait_for(looked.wait(), timeout=10)
    closing = asyncio.create_task(bench.hub.attach_closed(bridge))
    await asyncio.sleep(0)
    go_on.set()
    await asyncio.wait_for(waited_for.wait(), timeout=10)
    sweep.cancel()
    await asyncio.wait({sweep}, timeout=10)
    over.set()
    await asyncio.wait_for(closing, timeout=10)
    assert bench.attached_to(SESSION) is None
    assert bench.hub.entry(SESSION).session.control == "none"


async def test_one_cut_off_on_its_way_dials_again(bench: Bench) -> None:
    """A scan can be given up half way, and a bridge must not be lost between two places."""
    in_background()
    bridge = await bench.bridge()
    looked = asyncio.Event()

    async def never(pid: int) -> str | None:
        looked.set()
        await asyncio.Event().wait()
        return None

    bench.hub.process_start = never
    bench.used.add(SESSION)
    sweep = asyncio.create_task(bench.hub.sweep_ghosts())
    await asyncio.wait_for(looked.wait(), timeout=10)
    sweep.cancel()
    with pytest.raises(asyncio.CancelledError):
        await sweep
    assert not bridge.reachable
    bench.hub.process_start = bench.processes
    again = await bench.bridge()
    assert bench.attached_to(SESSION) is again


async def test_the_daemon_lets_go_of_them_when_it_stops(bench: Bench) -> None:
    in_background()
    bridge = await bench.bridge()
    await bench.hub.close()
    assert not bridge.reachable


# ------------------------------------------------------------------------- close


class Stops:
    """`claude stop`, as the device runs it: what it was asked, and what comes of it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, outcome: Any) -> None:
        self.asked: list[tuple[str, ...]] = []
        self.given: list[float] = []

        async def run(*args: str, timeout: float, **options: Any) -> Finished:
            self.asked.append(args)
            self.given.append(timeout)
            result = await outcome() if callable(outcome) else outcome
            if isinstance(result, Exception):
                raise result
            return Finished(code=result, out=b"")

        monkeypatch.setattr(helper_process, "run_helper", run)
        monkeypatch.setattr(runtime, "resolve_binary", lambda: "/bin/claude")


Running = tuple[Built, asyncio.subprocess.Process, Terminal]


@pytest.fixture
async def running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Running]:
    """A background session with a conversation, its bridge attached and its process a real one."""
    monkeypatch.setattr(transcripts, "find_transcript", lambda session_id: None)
    built = Built(tmp_path, claude())
    process = await cli()
    terminal = Terminal(process.pid)
    await attached(built, process.pid, terminal)
    in_background("s-1", pid=process.pid, procStart="s")
    machine(monkeypatch, [standing_in(process, COMMAND)])
    yield built, process, terminal
    await stop(process)
    await built.hub.close()
    built.registry.close()


def on_linux(running: Running, monkeypatch: pytest.MonkeyPatch, job_id: str) -> None:
    """The same machine on Linux, and the job the session's bridge names."""
    built, process, _ = running
    in_background("s-1", pid=process.pid)
    machine(monkeypatch, [Proc(pid=process.pid, ppid=1, start=TICKS, command=COMMAND)])
    names(built, job_id)


def names(built: Built, job_id: str) -> None:
    state = built.hub.entry("s-1").shared
    assert state is not None
    state.attachment.job_id = job_id


CLOSE = {"session_id": "s-1", "archived": True}


async def refused(built: Built) -> str:
    before = len(built.summaries())
    with pytest.raises(RcError) as refusal:
        await built.hub.archive(CLOSE)
    entry = built.hub.entry("s-1")
    assert (entry.session.archived, str(entry.session.control)) == (False, "shared")
    assert built.summaries()[before:] == []
    return str(refusal.value.code)


async def test_close_has_claude_code_stop_it(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, process, terminal = running
    end = process.terminate

    async def stopped() -> int:
        end()
        return 0

    stops = Stops(monkeypatch, stopped)
    result = await built.hub.archive(CLOSE)
    session = result["session"]
    assert (session["archived"], session["control"], session["state"]) == (True, "none", "stopped")
    assert stops.asked == [("/bin/claude", "stop", JOB)]
    # All of it, with a moment to see the process go, is within the time a close takes.
    assert 0 < stops.given[0] <= ending.CLOSE_WAIT - 1.0
    assert terminal.typed == []


@pytest.mark.parametrize("outcome", [1, TimeoutError(), FileNotFoundError()])
async def test_a_stop_that_fails_is_a_conflict_and_sends_no_signal(
    running: Running, monkeypatch: pytest.MonkeyPatch, outcome: int | Exception
) -> None:
    built, process, terminal = running
    monkeypatch.setattr("rc_client.agents.claude.background.SEE_IT_GO", 0.1)
    Stops(monkeypatch, outcome)
    sent = signals_sent(monkeypatch)
    assert await refused(built) == "conflict"
    assert (sent, terminal.typed, process.returncode) == ([], [], None)


async def test_one_that_has_ended_by_the_time_its_stop_fails_is_closed(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, process, _ = running
    end = process.terminate

    async def too_late() -> int:
        end()
        return 1

    Stops(monkeypatch, too_late)
    assert (await built.hub.archive(CLOSE))["session"]["archived"] is True


async def test_one_that_outlives_its_stop_is_a_conflict(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, process, _ = running

    async def still_there(pid: int, timeout: float) -> bool:
        return False

    built.hub.process_ended = still_there
    Stops(monkeypatch, 0)
    sent = signals_sent(monkeypatch)
    assert await refused(built) == "conflict"
    assert (sent, process.returncode) == ([], None)


async def test_one_whose_bridge_is_away_is_still_there_and_is_stopped(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Between two connections of its bridge, as after an update of the device."""
    built, process, _ = running
    cli_now = standing_in(process, COMMAND)
    fake_processes(monkeypatch, [cli_now, bridge_in(cli_now)])
    monkeypatch.setattr(hub_module, "EXIT_SETTLE", 0.0)
    state = built.hub.entry("s-1").shared
    assert state is not None
    await built.hub.attach_closed(state.attachment)
    assert str(built.hub.entry("s-1").session.control) == "terminal"
    end = process.terminate

    async def stopped() -> int:
        end()
        return 0

    stops = Stops(monkeypatch, stopped)
    assert (await built.hub.archive(CLOSE))["session"]["archived"] is True
    assert stops.asked == [("/bin/claude", "stop", JOB)]


async def test_one_that_works_in_another_session_by_now_is_not_stopped_for_this_one(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, process, _ = running
    in_background("s-2", pid=process.pid, procStart="s")
    stops = Stops(monkeypatch, 1)
    sent = signals_sent(monkeypatch)
    assert (await built.hub.archive(CLOSE))["session"]["archived"] is True
    assert (stops.asked, sent, process.returncode) == ([], [], None)


async def test_one_there_is_no_claude_code_to_stop_with_is_not_the_device_s_to_close(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, _, _ = running
    stops = Stops(monkeypatch, 0)
    monkeypatch.setattr(runtime, "resolve_binary", lambda: None)
    sent = signals_sent(monkeypatch)
    assert await refused(built) == "unsupported"
    assert (stops.asked, sent) == ([], [])


async def test_on_linux_close_takes_the_job_from_the_bridge(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, process, _ = running
    on_linux(running, monkeypatch, JOB)
    end = process.terminate

    async def stopped() -> int:
        end()
        return 0

    stops = Stops(monkeypatch, stopped)
    assert (await built.hub.archive(CLOSE))["session"]["archived"] is True
    assert stops.asked == [("/bin/claude", "stop", JOB)]


async def test_on_linux_one_whose_older_bridge_names_no_job_is_not_the_device_s_to_close(
    running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, _, _ = running
    on_linux(running, monkeypatch, "")
    stops = Stops(monkeypatch, 0)
    sent = signals_sent(monkeypatch)
    assert await refused(built) == "unsupported"
    assert (stops.asked, sent) == ([], [])


@pytest.mark.parametrize("start", ["s", TICKS])
async def test_a_cli_that_only_inherited_the_variable_is_closed_like_any_other(
    running: Running, monkeypatch: pytest.MonkeyPatch, start: str
) -> None:
    """And the background session it was started from is not stopped in its place."""
    built, process, terminal = running
    in_background("s-1", pid=process.pid, procStart="s", kind="interactive", jobId=None)
    machine(
        monkeypatch,
        [Proc(pid=process.pid, ppid=1, start=start, command="claude", has_tty=True)],
    )
    names(built, JOB)
    terminal.on_exit = process
    stops = Stops(monkeypatch, 0)
    assert (await built.hub.archive(CLOSE))["session"]["archived"] is True
    assert (stops.asked, terminal.typed) == ([], ["/exit\r"])
