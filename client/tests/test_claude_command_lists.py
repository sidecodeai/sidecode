"""Amendment A80: Claude Code is asked for its commands where the session is, and not too often."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude import command_lists, initialize, plugin
from rc_client.agents.registry import CommandsSpec
from rc_client.helper_process import Finished
from rc_client.models import Session

MINE = {"name": "mine", "description": "A skill (user)", "source": "user", "builtin": None}
USAGE = {"name": "usage", "description": "Show usage", "builtin": True}


def answered(*rows: dict[str, Any]) -> Finished:
    told = {"subtype": "success", "response": {"commands": list(rows)}}
    frames = [{"type": "system"}, {"type": "control_response", "response": told}]
    return Finished(0, "\n".join(map(json.dumps, frames)).encode() + b"\n")


class Claude:
    """The stand-in for the CLI: where it was started, with what, and what it answers next."""

    def __init__(self) -> None:
        self.answer: Finished | Exception = answered(MINE, USAGE)
        self.asked: list[tuple[str, str]] = []
        self.argv: tuple[str, ...] = ()

    async def __call__(self, *argv: str, **how: Any) -> Finished:
        self.argv = argv
        self.asked.append((how["cwd"], argv[argv.index("--setting-sources") + 1]))
        await asyncio.sleep(0)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Clock:
    now = 1000.0

    def monotonic(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(command_lists, "time", clock)
    return clock


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> Claude:
    stand_in = Claude()
    monkeypatch.setattr(initialize, "run_helper", stand_in)
    return stand_in


async def names(control: Any, cwd: str = "/repo", **known: Any) -> list[str]:
    session = Session(session_id="s1", device_id="d1", agent="claude", cwd=cwd, control=control)
    spec = CommandsSpec(session, **{"path": "/bin/claude", **known})
    return [command.name for command in await plugin.commands(spec)]


async def test_a_terminal_has_the_persons_own_and_a_session_of_the_devices_has_not(
    cli: Claude,
) -> None:
    assert await names("shared") == ["mine"]
    assert await names("terminal") == ["mine"]
    assert await names("none") == ["mine", "usage"]
    assert await names("none", claude_sources=["project"]) == ["mine", "usage"]

    assert cli.asked == [
        ("/repo", "user,project,local"),
        ("/repo", "project,local"),
        ("/repo", "project"),
    ]


async def test_the_question_runs_no_hook_no_server_and_leaves_no_session(cli: Claude) -> None:
    await names("shared")
    assert json.loads(cli.argv[cli.argv.index("--settings") + 1]) == {"disableAllHooks": True}
    assert {"--strict-mcp-config", "--no-session-persistence"} <= set(cli.argv)


async def test_an_answer_is_kept_for_a_while(cli: Claude, clock: Clock) -> None:
    await asyncio.gather(*(names("none") for _ in range(3)))
    clock.now += command_lists.KEPT_S - 1
    await names("none")
    assert len(cli.asked) == 1

    await names("none", cwd="/other")
    clock.now += 2
    await names("none")
    assert [cwd for cwd, _ in cli.asked] == ["/repo", "/other", "/repo"]


async def test_an_updated_cli_is_asked_again(cli: Claude, tmp_path: Path) -> None:
    binary = tmp_path / "claude"
    binary.symlink_to(tmp_path / "2.1.358")
    await names("none", path=str(binary))
    binary.unlink()
    binary.symlink_to(tmp_path / "2.1.359")
    await names("none", path=str(binary))
    assert len(cli.asked) == 2


@pytest.mark.parametrize(
    "failure",
    [TimeoutError(), FileNotFoundError(), Finished(1, b""), answered()],
    ids=["too slow", "the folder is gone", "silent", "an empty list"],
)
async def test_a_cli_that_does_not_say_leaves_compact(
    failure: Finished | Exception, cli: Claude, clock: Clock
) -> None:
    cli.answer = failure
    assert await names("shared") == ["compact"]
    assert await names("shared", path=None) == ["compact"]


async def test_a_cli_that_did_not_say_is_asked_again_soon(cli: Claude, clock: Clock) -> None:
    told, cli.answer = cli.answer, TimeoutError()
    assert await names("shared") == ["compact"]
    cli.answer = told
    clock.now += command_lists.FAILED_KEPT_S - 1
    assert await names("shared") == ["compact"]
    clock.now += 2
    assert await names("shared") == ["mine"]
    assert len(cli.asked) == 2


async def test_the_last_list_stands_while_the_cli_does_not_answer(
    cli: Claude, clock: Clock
) -> None:
    await names("shared")
    cli.answer = TimeoutError()
    clock.now += command_lists.KEPT_S + 1
    assert await names("shared") == ["mine"]
    assert len(cli.asked) == 2


async def test_the_directories_remembered_are_bounded(cli: Claude) -> None:
    for number in range(command_lists.MAX_KEPT + 5):
        await names("none", cwd=f"/repo-{number}")
    assert len(command_lists._kept) == command_lists.MAX_KEPT
