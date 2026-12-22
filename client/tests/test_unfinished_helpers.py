"""What each part of the device makes of a helper that prints on and never finishes.

A machine that is busy enough does this to any of them: `ps` alone prints hundreds of kilobytes,
and a scan that waited for one it had given up on never came back, nor did the loop it ran in.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from rc_client import git, procscan
from rc_client.agents.antigravity import presence as agy_presence
from rc_client.agents.antigravity import runtime as agy_runtime
from rc_client.agents.antigravity import usage as agy_usage
from rc_client.agents.antigravity.usage import UsageFailed
from rc_client.agents.claude import keychain
from rc_client.agents.claude import runtime as claude_runtime
from rc_client.agents.claude.keychain import KeychainUnreadable
from rc_client.agents.claude.keychain import read_keychain as read_real_keychain
from rc_client.agents.codex import runtime as codex_runtime
from rc_client.agents.codex.daemon import control as codex_control
from rc_client.agents.grok import runtime as grok_runtime
from rc_client.agents.grok import service as grok_service
from rc_client.agents.grok.service import GrokLeaderService
from rc_client.agents.pi import runtime as pi_runtime
from tests.process_helpers import busy_loop, let_go, promptly, until, watch_children

LIMIT = 0.1


async def agy_quota(program: str) -> str:
    with pytest.raises(UsageFailed) as failed:
        await agy_usage.query(program)
    return failed.value.reason


async def claude_credential(program: str) -> None:
    with pytest.raises(KeychainUnreadable):
        await read_real_keychain()


async def grok_leader_kill(program: str) -> None:
    await GrokLeaderService.__new__(GrokLeaderService)._kill_leader(program)


async def codex_daemon_start(program: str) -> tuple[bool, str]:
    return await codex_control.run(program, "start")


# How each part asks, given the program, and what it makes of an answer that never comes whole.
ASKED: dict[str, tuple[Callable[[str], Awaitable[Any]], Any]] = {
    "a process scan": (lambda program: procscan._run(program, timeout=LIMIT), (124, "")),
    "git": (lambda _: git._git("/", "status", timeout=LIMIT), (124, "", "git timed out")),
    "the programs agy runs in": (lambda _: agy_presence._programs([1]), ({}, False)),
    "agy's version": (agy_runtime.probe_version, None),
    "agy's quota": (agy_quota, agy_usage.SLOW),
    "claude's version": (claude_runtime.probe_version, None),
    "claude's credential": (claude_credential, None),
    "codex's version": (codex_runtime.probe_version, None),
    "the codex daemon": (
        codex_daemon_start,
        (False, "could not run `codex app-server daemon start`: "),
    ),
    "grok's version": (grok_runtime.probe_version, None),
    "the grok leader": (grok_leader_kill, None),
    "pi's version": (pi_runtime.probe_version, None),
}


@pytest.fixture
def endless(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A program that prints for ever, which `git`, `ps` and `security` are as well."""
    programs = tmp_path / "bin"
    programs.mkdir()
    for name in ("endless", "git", "ps", "security"):
        program = programs / name
        program.write_text("#!/bin/sh\nexec yes\n", encoding="utf-8")
        program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{programs}:/usr/bin:/bin")
    # What is asked through a program on a Mac is read from `/proc` on Linux.
    monkeypatch.setattr(agy_presence, "IS_LINUX", False)
    monkeypatch.setattr(keychain, "IS_MACOS", True)
    for module, name in (
        (agy_presence, "PROGRAM_TIMEOUT"),
        (agy_runtime, "VERSION_TIMEOUT"),
        (agy_usage, "USAGE_TIMEOUT"),
        (claude_runtime, "VERSION_TIMEOUT"),
        (keychain, "KEYCHAIN_TIMEOUT"),
        (codex_runtime, "VERSION_TIMEOUT"),
        (codex_control, "COMMAND_TIMEOUT"),
        (grok_runtime, "VERSION_TIMEOUT"),
        (grok_service, "KILL_TIMEOUT"),
        (pi_runtime, "VERSION_TIMEOUT"),
    ):
        monkeypatch.setattr(module, name, LIMIT)
    return str(programs / "endless")


@pytest.mark.parametrize("asked", ASKED)
async def test_a_helper_that_never_finishes_is_given_up_and_leaves_nothing(
    endless: str, monkeypatch: pytest.MonkeyPatch, asked: str
) -> None:
    ask, answer = ASKED[asked]
    children = watch_children(monkeypatch)

    async with busy_loop():
        assert await promptly(ask(endless)) == answer

    assert len(children) == 1
    await until(lambda: let_go(children[0]))
