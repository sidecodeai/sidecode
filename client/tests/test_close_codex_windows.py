"""Which Codex window a Close ends, for a thread on the shared daemon (A72).

The daemon says neither which thread a window is in nor that one has been closed. So a window is
ended only when it is certainly in the thread, and in every other case none is and the row is filed
all the same. Each test here says what the windows of one directory did, and asks which of them a
Close ends.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from pathlib import Path
from typing import Any

import pytest

from rc_client import procscan
from rc_client.agents.codex.daemon import service as service_module
from rc_client.agents.codex.daemon import terminals
from rc_client.agents.codex.daemon.session import CodexDaemonSession
from rc_client.errors import RcError
from rc_client.procscan import Proc
from tests.close_helpers import only_own_processes
from tests.test_close_dead_terminal import FILED, shared_thread, state_of
from tests.test_close_terminal import Tuis, closes_terminals
from tests.test_codex_daemon_sessions import (
    THREAD,
    Harness,
    child_row,
    harness,
    settle,
    started,
    thread_row,
)

__all__ = ["harness", "only_own_processes"]

# When THREAD was opened, in milliseconds, which is what its id begins with. Every other time here
# is told in seconds from the full second before.
OPENED = int(THREAD.replace("-", "")[:12], 16)
WINDOW = 4100
RESUMING = f"codex resume {THREAD}"
# A window that opened the thread as it started, and one that was started to go back to it. Either
# has to have stayed in it, so the two are put through the same times.
IN_THE_THREAD = pytest.mark.parametrize("command", ["codex", RESUMING], ids=["opened", "resumed"])


@pytest.fixture(autouse=True)
def start_times_as_ps_prints_them(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(procscan, "IS_LINUX", False)


def window(at: int = -1, command: str = "codex", pid: int = WINDOW) -> Proc:
    """A window that was started then."""
    start = time.strftime("%a %b %d %H:%M:%S %Y", time.gmtime(OPENED // 1000 + at))
    return Proc(pid=pid, ppid=1, start=start, command=command)


def opened(at: int) -> str:
    """The id of a thread that was opened then."""
    return str(uuid.UUID(int=(OPENED // 1000 + at) * 1000 << 80 | 7 << 76 | 2 << 62))


def used(thread_id: str, at: int, **extra: Any) -> dict[str, Any]:
    """What the daemon says of a thread that was last used then."""
    return thread_row(thread_id, updatedAt=OPENED // 1000 + at, **extra)


async def lists(harness: Harness, *rows: dict[str, Any], empty: str | None = None) -> None:
    """The daemon has these threads loaded, and the device has just asked.

    One with nothing in it is only named, and the device asks what it is.
    """
    loaded = [row["id"] for row in rows]
    if empty is not None:
        loaded.append(empty)
        harness.daemon.replies["thread/read"] = {"thread": thread_row(empty, preview="")}
    harness.daemon.replies["thread/list"] = {"data": list(rows)}
    harness.daemon.replies["thread/loaded/list"] = {"data": loaded}
    await harness.service.refresh()


async def opens(harness: Harness, thread_id: str, **extra: Any) -> None:
    """Some window opens a thread, and nothing has been typed in it yet."""
    row = thread_row(thread_id, preview="", **extra)
    await harness.daemon.notify("thread/started", {"thread": row})
    await settle(lambda: harness.service.knows(thread_id))


async def ended(
    harness: Harness,
    monkeypatch: pytest.MonkeyPatch,
    *windows: Proc,
    elsewhere: tuple[Proc, ...] = (),
    thread_id: str = THREAD,
    cwd: str = "/repo",
) -> list[int]:
    """Close a row while these windows run in the directory: the row goes, and these end."""
    tuis = Tuis(monkeypatch, Path(cwd), *windows, elsewhere=elsewhere)
    result = await harness.hub.archive({"session_id": thread_id, "archived": True})
    assert state_of(result["session"]) == FILED
    return tuis.signalled


# ------------------------------------------------- the window that went into the thread


@pytest.mark.parametrize(("at", "is_its_own"), [(-10, False), (-9, True), (0, True), (1, False)])
async def test_a_window_is_ended_with_the_thread_it_opened_as_it_started(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, at: int, is_its_own: bool
) -> None:
    """Within ten seconds. One started at another time is another window: a new one, the thread's
    own being long gone, or one with an app-server of its own and nothing typed in it yet."""
    await shared_thread(harness, monkeypatch)
    assert await ended(harness, monkeypatch, window(at)) == ([WINDOW] if is_its_own else [])


async def test_the_thread_of_a_window_that_is_ended_stays_in_codex(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    assert await ended(harness, monkeypatch, window()) == [WINDOW]
    asked = [method for method, _ in harness.daemon.calls]
    assert "thread/unsubscribe" in asked
    assert "thread/archive" not in asked


async def test_nobody_can_tell_which_of_several_windows_it_is(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    assert await ended(harness, monkeypatch, window(), window(-600, pid=4200)) == []


@pytest.mark.parametrize("cwd", ["/repo", "/elsewhere"])
async def test_a_window_started_to_resume_the_thread_is_ended_wherever_it_runs(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, cwd: str
) -> None:
    """Whatever other window is in the thread's directory: this one names the thread."""
    await shared_thread(harness, monkeypatch)
    other, resumed = window(-600, pid=4200), window(60, RESUMING)
    if cwd == "/repo":
        assert await ended(harness, monkeypatch, other, resumed) == [WINDOW]
    else:
        assert await ended(harness, monkeypatch, other, elsewhere=(resumed,)) == [WINDOW]


async def test_two_windows_that_name_the_thread_keep_it_open(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = await shared_thread(harness, monkeypatch)
    tuis = Tuis(monkeypatch, Path("/repo"), window(60, RESUMING), window(90, RESUMING, 4200))
    with pytest.raises(RcError) as refusal:
        await harness.hub.archive({"session_id": THREAD, "archived": True})
    assert refusal.value.code == "unsupported"
    assert (entry.session.archived, str(entry.session.control)) == (False, "shared")
    assert tuis.signalled == []


@pytest.mark.parametrize(
    "command",
    [
        "codex resume",
        "codex resume --last",
        "codex resume the-build",
        f"codex --yolo resume {opened(-600)}",
        "codex agents",
        "codex fork",
        # It opens a copy, and is in that one.
        f"codex fork {THREAD}",
    ],
)
async def test_a_window_started_for_an_old_thread_did_not_open_this_one(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    """It may still show the list to choose from, or be in a thread of another directory."""
    await shared_thread(harness, monkeypatch)
    assert await ended(harness, monkeypatch, window(command=command)) == []


async def test_a_window_with_a_first_message_or_options_is_like_any_other(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    asks = window(command="codex --yolo fix the build")
    assert await ended(harness, monkeypatch, asks) == [WINDOW]


# ------------------------------------------------------------- and has stayed in it


@IN_THE_THREAD
async def test_a_window_that_went_on_with_new_is_in_neither_row(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    """`/new` leaves the first thread, and the second one was not opened as the window started."""
    await shared_thread(harness, monkeypatch)
    second = opened(60)
    await opens(harness, second)
    # Nothing has been typed there yet, so it has no row.
    assert second not in harness.hub.entries
    assert await ended(harness, monkeypatch, window(command=command)) == []

    await lists(harness, used(THREAD, 30), used(second, 90))
    assert harness.hub.entry(second).session.control == "shared"
    assert await ended(harness, monkeypatch, window(command=command), thread_id=second) == []


@pytest.mark.parametrize(
    ("cwd", "may_be_there"), [("/repo", True), ("/elsewhere", True), ("/other", False)]
)
async def test_a_window_that_runs_elsewhere_goes_on_in_either_directory(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, cwd: str, may_be_there: bool
) -> None:
    """Codex asks whether to work in the thread's directory or in the one it was started in."""
    await shared_thread(harness, monkeypatch)
    await opens(harness, opened(60), cwd=cwd)
    resumed = (window(command=RESUMING),)
    signalled = await ended(harness, monkeypatch, elsewhere=resumed)
    assert signalled == ([] if may_be_there else [WINDOW])


@pytest.mark.parametrize(("worktree", "is_of_it"), [("1a2b/repo", True), ("1a2b/other", False)])
async def test_new_can_take_a_window_to_a_git_worktree_of_its_directory(
    harness: Harness,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    worktree: str,
    is_of_it: bool,
) -> None:
    """Codex asks where the thread is to run; the window's process stays where it was."""
    monkeypatch.setattr(terminals, "WORKTREES", tmp_path)
    await shared_thread(harness, monkeypatch)
    await opens(harness, opened(60), cwd=str(tmp_path / worktree))
    assert await ended(harness, monkeypatch, window()) == ([] if is_of_it else [WINDOW])


@IN_THE_THREAD
@pytest.mark.parametrize(("at", "may_be_there"), [(-2, False), (-1, True), (60, True)])
async def test_a_window_that_went_on_with_resume_is_left_alone(
    harness: Harness,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    at: int,
    may_be_there: bool,
) -> None:
    """An older thread used since the window was started may be used there.

    The daemon tells full seconds, so one used in the very second of the start counts.
    """
    await shared_thread(harness, monkeypatch)
    await lists(harness, used(THREAD, 0), used(opened(-600), at))
    signalled = await ended(harness, monkeypatch, window(command=command))
    assert signalled == ([] if may_be_there else [WINDOW])


@IN_THE_THREAD
async def test_a_word_heard_in_another_thread_counts_before_the_daemon_lists_it(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    await shared_thread(harness, monkeypatch)
    older = opened(-600)
    await lists(harness, used(THREAD, 0), used(older, -300))
    await harness.daemon.echo_prompt(older, "go on", item_id="u1", client_id="tui-7")
    await settle(lambda: harness.hub.entry(older).session.control == "shared")
    assert await ended(harness, monkeypatch, window(command=command)) == []


async def tells(harness: Harness, method: str, **params: Any) -> None:
    """The daemon tells every client something, and the device has heard it."""
    await harness.daemon.notify(method, params)
    # The answers to these requests come behind it.
    await harness.service.refresh()


@IN_THE_THREAD
async def test_a_window_that_went_on_with_resume_is_left_alone_before_it_speaks(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    """All that says so is the state of the goal, which every client gets when one comes."""
    await shared_thread(harness, monkeypatch)
    older = opened(-600)
    await lists(harness, used(THREAD, 0), used(older, -300))
    await tells(harness, "thread/goal/cleared", threadId=older)
    assert await ended(harness, monkeypatch, window(command=command)) == []


async def test_a_resume_of_the_device_that_was_refused_hides_no_window(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody is told of that one, so the next notice is not the answer to it."""
    await shared_thread(harness, monkeypatch)
    older = opened(-600)
    harness.daemon.errors["thread/resume"] = "no rollout found"
    await lists(harness, used(THREAD, 0), used(older, -300))
    await tells(harness, "thread/goal/cleared", threadId=older)
    assert await ended(harness, monkeypatch, window()) == []


async def test_nor_does_one_that_was_never_answered(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whether the daemon has told anybody of it cannot be known, and it may never."""
    await shared_thread(harness, monkeypatch)
    older = opened(-600)
    await lists(harness, used(THREAD, 0), used(older, -300))
    harness.daemon.silent.add("thread/resume")
    with pytest.raises(RcError):
        await harness.service.client.request("thread/resume", {"threadId": older}, timeout=0.05)
    await tells(harness, "thread/goal/cleared", threadId=older)
    assert await ended(harness, monkeypatch, window()) == []


async def test_a_goal_that_moves_on_in_a_turn_says_nothing_of_the_window(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    older = opened(-600)
    await lists(harness, used(THREAD, 0), used(older, -300))
    await tells(harness, "thread/goal/updated", threadId=older, turnId="u1")
    assert await ended(harness, monkeypatch, window()) == [WINDOW]


@pytest.mark.parametrize("command", ["codex --no-daemon", "codex -p work", "codex --profile=work"])
async def test_a_window_with_an_app_server_of_its_own_opened_no_thread_here(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    """Until somebody types in it, only its command line tells it from the one that did."""
    await shared_thread(harness, monkeypatch)
    assert await ended(harness, monkeypatch, window(command=command)) == []


@pytest.mark.parametrize(("at", "may_be_there"), [(-2, False), (-1, True)])
async def test_an_empty_thread_counts_when_it_was_opened_since(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, at: int, may_be_there: bool
) -> None:
    """What the daemon calls the last use of one is the time it was asked."""
    await shared_thread(harness, monkeypatch)
    await lists(harness, used(THREAD, 0), empty=opened(at))
    assert await ended(harness, monkeypatch, window()) == ([] if may_be_there else [WINDOW])


@IN_THE_THREAD
async def test_a_thread_used_in_another_directory_says_nothing_of_the_window(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    await shared_thread(harness, monkeypatch)
    await lists(harness, used(THREAD, 0), used(opened(30), 60, cwd="/elsewhere"))
    there = (window(29, pid=4200),)
    signalled = await ended(harness, monkeypatch, window(command=command), elsewhere=there)
    assert signalled == [WINDOW]


async def test_a_thread_of_a_directory_nobody_knows_may_be_one_of_this(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    await lists(harness, used(THREAD, 0), used(opened(30), 60, cwd=""))
    assert await ended(harness, monkeypatch, window()) == []


async def test_what_is_no_session_says_nothing_of_the_window(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A subagent the thread started, and a thread another application opened."""
    await shared_thread(harness, monkeypatch)
    child, foreign = opened(30), opened(60)
    await harness.daemon.notify("thread/started", {"thread": child_row(thread_id=child)})
    another = thread_row(foreign, originator="Codex Desktop")
    await harness.daemon.notify("thread/started", {"thread": another})
    harness.daemon.replies["thread/loaded/list"] = {"data": [THREAD, child, foreign]}
    await harness.service.refresh()
    assert set(harness.hub.entries) == {THREAD}
    assert await ended(harness, monkeypatch, window()) == [WINDOW]


@pytest.mark.parametrize("seen", [False, True])
async def test_a_thread_an_app_launched_counts_once_a_terminal_was_seen_in_it(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, seen: bool
) -> None:
    here = str(tmp_path)
    monkeypatch.setattr(harness.terminals, "cwds", {here})
    await shared_thread(harness, monkeypatch, cwd=here)
    launched = opened(60)
    harness.daemon.replies["thread/start"] = {"thread": {"id": launched}}
    await harness.hub.create({"agent": "codex", "cwd": here})
    if seen:
        runner = harness.hub.entry(launched).runner
        assert isinstance(runner, CodexDaemonSession)
        runner.claim_terminal()
    assert await ended(harness, monkeypatch, window(), cwd=here) == ([] if seen else [WINDOW])


async def test_an_empty_thread_that_is_no_longer_loaded_has_no_window_in_it(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    abandoned = opened(60)
    await opens(harness, abandoned)
    await harness.daemon.unload(abandoned)
    await lists(harness, used(THREAD, 0))
    assert await ended(harness, monkeypatch, window()) == [WINDOW]


# ------------------------------------------------- in a thread an app launched


async def launches(harness: Harness, thread_id: str, here: str) -> None:
    """An app starts a session, whose thread is this one."""
    harness.daemon.replies["thread/start"] = {"thread": {"id": thread_id}}
    await harness.hub.create({"agent": "codex", "cwd": here})


async def types(harness: Harness, thread_id: str, here: str) -> None:
    """Somebody types in the window that is in this thread, and the daemon lists nothing yet."""
    harness.daemon.replies["thread/read"] = {"thread": thread_row(thread_id, cwd=here)}
    await harness.daemon.echo_prompt(thread_id, "go on", item_id="u1", client_id="tui-7")
    await settle(lambda: says_a_terminal_is_in_it(harness, thread_id))


def says_a_terminal_is_in_it(harness: Harness, thread_id: str) -> bool:
    entry = harness.hub.entries.get(thread_id)
    return entry is not None and entry.session.control == "shared"


async def resumes_a_launched_thread(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, here: str
) -> None:
    """A window was started to go on with a thread an app launched, and somebody types there."""
    closes_terminals(harness.hub, monkeypatch)
    monkeypatch.setattr(harness.terminals, "cwds", {here})
    await started(harness, loaded=[])
    await launches(harness, THREAD, here)
    await types(harness, THREAD, here)
    assert harness.hub.entry(THREAD).session.origin == "remote"


@pytest.mark.parametrize("others", [False, True], ids=["alone", "beside_one_an_app_uses"])
async def test_a_window_that_stayed_in_a_launched_thread_is_ended(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, others: bool
) -> None:
    """Another thread an app launched there says nothing of the window, however busy it is."""
    here = str(tmp_path)
    await resumes_a_launched_thread(harness, monkeypatch, here)
    if others:
        launched = opened(60)
        await launches(harness, launched, here)
        await harness.hub.send({"id": "req-1", "session_id": launched, "text": "go"})
        await lists(harness, used(launched, 90, cwd=here), used(THREAD, 30, cwd=here))
        entry = harness.hub.entry(launched)
        assert isinstance(entry.runner, CodexDaemonSession)
        assert entry.runner.busy and entry.session.control == "remote"
    assert await ended(harness, monkeypatch, window(command=RESUMING), cwd=here) == [WINDOW]


@pytest.mark.parametrize("typed", [False, True])
async def test_a_window_that_went_on_from_a_launched_thread_is_left_alone(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, typed: bool
) -> None:
    """The row it left says that a terminal is in it until the daemon lists the new thread."""
    here = str(tmp_path)
    await resumes_a_launched_thread(harness, monkeypatch, here)
    second = opened(60)
    await opens(harness, second, cwd=here)
    if typed:
        await types(harness, second, here)
    else:
        await harness.service.refresh_terminals()
    assert says_a_terminal_is_in_it(harness, THREAD)
    assert await ended(harness, monkeypatch, window(command=RESUMING), cwd=here) == []


async def test_beside_a_second_window_the_row_it_left_says_so_for_good(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """There are as many windows as threads with one in them: the new one and the one it left."""
    here = str(tmp_path)
    await resumes_a_launched_thread(harness, monkeypatch, here)
    monkeypatch.setattr(harness.terminals, "counts", {here: 2})
    second, older = opened(60), opened(-600)
    await opens(harness, second, cwd=here)
    await types(harness, second, here)
    rows = [used(second, 90, cwd=here), used(THREAD, 30, cwd=here), used(older, -300, cwd=here)]
    for _ in range(2):
        await lists(harness, *rows)
    assert says_a_terminal_is_in_it(harness, THREAD)
    windows = window(command=RESUMING), window(-600, pid=4200)
    assert await ended(harness, monkeypatch, *windows, cwd=here) == []


# ------------------------------------------------------------- what nobody can tell


@IN_THE_THREAD
async def test_a_start_that_cannot_be_read_ends_nothing(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    await shared_thread(harness, monkeypatch)
    assert await ended(harness, monkeypatch, Proc(WINDOW, 1, "s", command)) == []


async def test_an_id_that_does_not_say_when_its_thread_was_opened_ends_nothing(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    unknown = "0b1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d"
    await shared_thread(harness, monkeypatch)
    await lists(harness, used(THREAD, 0), used(unknown, -600))
    assert await ended(harness, monkeypatch, window()) == []
    assert await ended(harness, monkeypatch, window(), thread_id=unknown) == []


@IN_THE_THREAD
async def test_without_the_daemon_nothing_is_ended(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    await shared_thread(harness, monkeypatch)
    await harness.daemon.stop()
    await settle(lambda: not harness.service.ready)
    assert await ended(harness, monkeypatch, window(command=command)) == []


async def test_while_the_threads_are_read_for_the_first_time_nothing_is_ended(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The device has just started, and may not have come to the one the window went on to."""
    closes_terminals(harness.hub, monkeypatch)
    harness.daemon.silent = {"thread/read"}
    starting = asyncio.create_task(started(harness, loaded=[THREAD, opened(60)]))
    try:
        await harness.daemon.wait_for_call("thread/read")
        await harness.daemon.echo_prompt(THREAD, "go on", item_id="u1", client_id="tui-7")
        await settle(lambda: harness.hub.entry(THREAD).session.control == "shared")
        assert await ended(harness, monkeypatch, window()) == []
    finally:
        starting.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await starting


async def test_a_listing_that_fails_ends_nothing(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await shared_thread(harness, monkeypatch)
    harness.daemon.errors["thread/list"] = "busy"
    await harness.service.refresh()
    assert await ended(harness, monkeypatch, window()) == []


# -------------------------------------------------------------- the rows left behind


async def test_a_closed_row_stays_closed_when_codex_unloads_its_thread(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """That is a minute after the device let go of it, so the close itself is long over."""
    monkeypatch.setattr(service_module, "CLOSING_GRACE_S", 0.0)
    entry = await shared_thread(harness, monkeypatch)
    assert await ended(harness, monkeypatch, window()) == [WINDOW]
    resumed = harness.daemon.sent("thread/resume")
    await harness.daemon.unload(THREAD)
    await opens(harness, opened(60))
    assert state_of(entry.session.to_dict()) == FILED
    assert harness.daemon.sent("thread/resume") == resumed


async def test_closing_the_row_of_a_closed_window_leaves_the_others_shared(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three windows, and the first is closed. The scan only counts two, and gives them to the
    threads used last, of which that window's is one."""
    monkeypatch.setattr(service_module, "CLOSING_GRACE_S", 0.0)
    await shared_thread(harness, monkeypatch)
    second, third = opened(60), opened(120)
    harness.terminals.counts = {"/repo": 3}
    rows = [used(THREAD, 300), used(second, 200), used(third, 400)]
    await lists(harness, *rows)
    harness.terminals.counts = {"/repo": 2}
    await harness.service.refresh()

    def control() -> dict[str, str]:
        return {
            name: str(harness.hub.entry(name).session.control) for name in (THREAD, second, third)
        }

    assert control() == {THREAD: "shared", second: "none", third: "shared"}
    assert await ended(harness, monkeypatch, window(59, pid=4200), window(119, pid=4300)) == []
    await harness.service.refresh()
    assert control() == {THREAD: "none", second: "shared", third: "shared"}

    # Nor does it take the place of one of them when Codex unloads its thread.
    await harness.daemon.unload(THREAD)
    harness.daemon.replies["thread/loaded/list"] = {"data": [second, third]}
    await harness.service.refresh()
    await harness.service.refresh()
    assert control() == {THREAD: "none", second: "shared", third: "shared"}
    assert harness.hub.entry(THREAD).session.archived is True
