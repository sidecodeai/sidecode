"""Helpers that do not finish and children that do not go: neither may hold up who waits."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
from pathlib import Path

import pytest

from rc_client.helper_process import Finished, end_child, run_helper
from tests.process_helpers import (
    LEAVES_ONE_BEHIND,
    SOON,
    busy_loop,
    left_behind,
    let_go,
    promptly,
    until,
    watch_children,
)

# A child that only a SIGKILL ends; it says when it has stopped listening for the SIGTERM.
IGNORES_SIGTERM = 'trap "" TERM; echo ready; exec sleep 30'


async def test_a_helper_answers_with_its_status_and_what_it_printed() -> None:
    say = ("sh", "-c", "echo out; echo err >&2; exit 3")

    assert await run_helper(*say, timeout=SOON) == Finished(3, b"out\n")
    apart = await run_helper(*say, timeout=SOON, stderr=subprocess.PIPE)
    assert apart == Finished(3, b"out\n", b"err\n")
    folded = await run_helper(*say, timeout=SOON, stderr=subprocess.STDOUT)
    assert folded == Finished(3, b"out\nerr\n")


async def test_a_helper_runs_where_and_with_what_it_is_told_and_has_no_input(
    tmp_path: Path,
) -> None:
    env = {"PATH": os.environ["PATH"], "GREETING": "hello"}

    done = await run_helper(
        "sh", "-c", 'cat; echo "$GREETING"; pwd', timeout=SOON, env=env, cwd=str(tmp_path)
    )

    greeting, folder = done.out.decode().splitlines()
    assert greeting == "hello"
    assert Path(folder).resolve() == tmp_path.resolve()


async def test_a_helper_finds_what_it_is_given_on_its_input_and_then_its_end() -> None:
    assert await run_helper("cat", timeout=SOON, given=b"a question\n") == Finished(
        0, b"a question\n"
    )
    # More than a pipe holds, to a child that never reads it: the answer is still whole.
    unread = await run_helper("echo", "done", timeout=SOON, given=b"x" * 1_000_000)
    assert unread == Finished(0, b"done\n")


async def test_a_helper_that_cannot_be_started_says_so(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        await run_helper(str(tmp_path / "missing"), timeout=SOON)
    plain = tmp_path / "plain"
    plain.touch()
    with pytest.raises(PermissionError):
        await run_helper(str(plain), timeout=SOON)


async def test_all_of_a_long_answer_arrives_and_nothing_stays_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    children = watch_children(monkeypatch)

    async with busy_loop():
        done = await run_helper("head", "-c", "400000", "/dev/zero", timeout=SOON)

    assert (done.code, len(done.out)) == (0, 400_000)
    await until(lambda: let_go(children[0]))


async def test_helpers_that_exit_at_once_all_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """A child may have gone before asyncio has its pipes ready."""
    children = watch_children(monkeypatch)

    answers = await promptly(asyncio.gather(*(run_helper("true", timeout=SOON) for _ in range(10))))

    assert answers == [Finished(0, b"")] * 10
    await until(lambda: all(let_go(child) for child in children))


async def test_a_helper_that_prints_without_end_is_given_up_in_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    children = watch_children(monkeypatch)

    async with busy_loop():
        with pytest.raises(TimeoutError):
            await promptly(run_helper("yes", timeout=0.1))

    await until(lambda: let_go(children[0]))


@pytest.mark.parametrize("turns", [1, 2, 3, 5, 50])
async def test_a_caller_that_is_cancelled_leaves_no_child_and_no_pipe(
    monkeypatch: pytest.MonkeyPatch, turns: int
) -> None:
    """Whenever it is cancelled: before the child runs, with half of its pipes ready, or later."""
    children = watch_children(monkeypatch)
    asking = asyncio.create_task(run_helper("sleep", "30", timeout=30))
    for _ in range(turns):
        await asyncio.sleep(0)

    asking.cancel()

    with pytest.raises(asyncio.CancelledError):
        await promptly(asking)
    await until(lambda: len(children) == 1 and let_go(children[0]))


async def test_a_process_the_helper_left_behind_holds_nobody_up(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """It still holds the output open, so whether all of it was read is never known."""
    children = watch_children(monkeypatch)
    note = tmp_path / "pid"

    with left_behind(note):
        with pytest.raises(TimeoutError):
            await promptly(run_helper("sh", "-c", LEAVES_ONE_BEHIND, "sh", str(note), timeout=0.5))
        await until(lambda: let_go(children[0]))


@pytest.mark.parametrize("refusal", [ProcessLookupError, PermissionError])
async def test_a_helper_that_has_gone_or_is_not_ours_to_kill_is_no_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    refusal: type[OSError],
) -> None:
    refused: list[subprocess.Popen[bytes]] = []

    class Unkillable(subprocess.Popen[bytes]):
        def kill(self) -> None:
            super().kill()
            refused.append(self)
            raise refusal

    monkeypatch.setattr(subprocess, "Popen", Unkillable)

    with pytest.raises(TimeoutError):
        await promptly(run_helper("sleep", "30", timeout=0.05))

    await until(lambda: bool(refused) and let_go(refused[0]))
    assert [record.message for record in caplog.records if record.levelname == "ERROR"] == []


async def test_a_child_that_ignores_being_asked_to_go_is_killed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    children = watch_children(monkeypatch)
    child = await asyncio.create_subprocess_exec(
        "sh", "-c", IGNORES_SIGTERM, stdout=subprocess.PIPE
    )
    assert child.stdout is not None
    assert await promptly(child.stdout.readline()) == b"ready\n"

    await promptly(end_child(child, grace=0.1))

    await until(lambda: let_go(children[0]))
    assert children[0].returncode == -signal.SIGKILL


async def test_a_child_whose_output_nobody_reads_is_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its stream has stopped reading by then, so asyncio's own `wait()` would never answer."""
    children = watch_children(monkeypatch)
    child = await asyncio.create_subprocess_exec("yes", stdout=subprocess.PIPE)
    transport = getattr(child, "_transport", None)
    assert transport is not None
    await until(lambda: not transport.get_pipe_transport(1).is_reading())

    await promptly(end_child(child))

    await until(lambda: let_go(children[0]))
    assert children[0].returncode == -signal.SIGTERM


async def test_a_child_has_gone_whoever_still_holds_its_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    children = watch_children(monkeypatch)
    note = tmp_path / "pid"
    with left_behind(note):
        child = await asyncio.create_subprocess_exec(
            "sh",
            "-c",
            f"{LEAVES_ONE_BEHIND}; exec sleep 30",
            "sh",
            str(note),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        await until(lambda: note.exists() and note.read_text().endswith("\n"))

        # Much longer than the test waits, so a wait for the pipe would show.
        await promptly(end_child(child, grace=SOON * 6))

        await until(lambda: let_go(children[0]))


async def test_input_the_child_never_read_keeps_nothing_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A pipe that is only closed first waits for its other end to take the rest of it."""
    children = watch_children(monkeypatch)
    note = tmp_path / "pid"
    with left_behind(note):
        child = await asyncio.create_subprocess_exec(
            "sh",
            "-c",
            'exec 3<&0; sleep 30 <&3 & echo $! > "$1"; exec sleep 30',
            "sh",
            str(note),
            stdin=subprocess.PIPE,
        )
        assert child.stdin is not None
        child.stdin.write(bytes(1024 * 1024))
        await until(lambda: note.exists() and note.read_text().endswith("\n"))

        await promptly(end_child(child))

        await until(lambda: let_go(children[0]))


async def test_a_child_that_has_already_gone_is_let_go_and_never_signalled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """What it left behind keeps its pipes open, and its pid may be another process's by then."""
    children = watch_children(monkeypatch)
    signals: list[str] = []
    note = tmp_path / "pid"
    with left_behind(note):
        child = await asyncio.create_subprocess_exec(
            "sh", "-c", LEAVES_ONE_BEHIND, "sh", str(note), stdout=subprocess.PIPE
        )
        await until(lambda: child.returncode is not None)
        monkeypatch.setattr(child, "terminate", lambda: signals.append("terminate"))
        monkeypatch.setattr(child, "kill", lambda: signals.append("kill"))

        await promptly(end_child(child, grace=SOON * 6))

        await until(lambda: let_go(children[0]))
    assert signals == []


async def test_a_close_that_is_cancelled_still_ends_the_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    children = watch_children(monkeypatch)
    child = await asyncio.create_subprocess_exec(
        "sh", "-c", IGNORES_SIGTERM, stdout=subprocess.PIPE
    )
    assert child.stdout is not None
    assert await promptly(child.stdout.readline()) == b"ready\n"
    ending = asyncio.create_task(end_child(child, grace=SOON * 6))
    await asyncio.sleep(0.05)

    ending.cancel()

    with pytest.raises(asyncio.CancelledError):
        await promptly(ending)
    await until(lambda: let_go(children[0]))
