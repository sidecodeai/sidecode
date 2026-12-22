"""Closing the connection to an agent ends the agent, whatever it left running (its own servers,
a watcher, a shell command) that still holds the agent's output open."""

from __future__ import annotations

import asyncio
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from rc_client.agents.antigravity.acp import AgyConnection
from rc_client.agents.codex.rpc import CodexAppServer
from rc_client.agents.grok.acp import GrokAgent
from rc_client.agents.pi.rpc import PiProcess
from tests.process_helpers import (
    LEAVES_ONE_BEHIND,
    left_behind,
    let_go,
    promptly,
    until,
    watch_children,
)

# Well under the five seconds an agent has to go, so that waiting them out for one that has gone
# shows.
AT_ONCE = 3.0

Connection = AgyConnection | CodexAppServer | GrokAgent | PiProcess

CONNECTIONS: dict[str, Callable[[str], Connection]] = {
    "codex": CodexAppServer,
    "grok": lambda program: GrokAgent(program, cwd="/"),
    "pi": lambda program: PiProcess(program, cwd="/"),
    "agy": lambda program: AgyConnection(program, cwd="/"),
}


@pytest.mark.parametrize("agent", CONNECTIONS)
async def test_a_close_waits_for_the_agent_and_not_for_what_it_left_running(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, agent: str
) -> None:
    children = watch_children(monkeypatch)
    note = tmp_path / "pid"
    connection = CONNECTIONS[agent]("unused")
    with left_behind(note):
        # Reads its input until that closes, as an agent does.
        connection._process = await asyncio.create_subprocess_exec(
            "sh",
            "-c",
            f"{LEAVES_ONE_BEHIND}; exec cat > /dev/null",
            "sh",
            str(note),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        await until(lambda: note.exists() and note.read_text().endswith("\n"))

        async with asyncio.timeout(AT_ONCE):
            await connection.close()

        await until(lambda: let_go(children[0]))


@pytest.mark.parametrize("agent", CONNECTIONS)
async def test_an_agent_that_has_already_gone_is_let_go_as_well(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, agent: str
) -> None:
    """Its pipes would stay open for as long as what it left running does."""
    children = watch_children(monkeypatch)
    note = tmp_path / "pid"
    connection = CONNECTIONS[agent]("unused")
    with left_behind(note):
        process = await asyncio.create_subprocess_exec(
            "sh",
            "-c",
            LEAVES_ONE_BEHIND,
            "sh",
            str(note),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        connection._process = process
        await until(lambda: process.returncode is not None)

        await promptly(connection.close())

        await until(lambda: let_go(children[0]))


async def test_an_agent_whose_start_is_cut_off_does_not_stay(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The tick that joins Grok's leader may be given up while the agent has yet to answer, and
    then nobody else is left to close it."""
    children = watch_children(monkeypatch)
    program = tmp_path / "silent"
    program.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    program.chmod(0o755)
    agent = GrokAgent(str(program), cwd="/", leader=True)
    starting = asyncio.create_task(agent.start())
    await until(lambda: bool(agent._pending))

    starting.cancel()

    with pytest.raises(asyncio.CancelledError):
        await promptly(starting)
    await until(lambda: let_go(children[0]))
