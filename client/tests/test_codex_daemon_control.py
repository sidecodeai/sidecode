"""Where the client starts the shared Codex app-server: beside its own service, not in it (A86).

systemd ends everything in the control group of a service when that stops. An app-server the client
had started there ended with each restart of the client, so an update had to wait for its turns.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from rc_client.agents.codex.daemon import control, server_process

USER = "0::/user.slice/user-1000.slice"
SERVICE = f"{USER}/user@1000.service/app.slice/rc-client.service\n"
STARTED = '{"status":"started","backend":"pid"}'
# What systemd-run says on a machine where nobody can give it a scope.
NO_MANAGER = "Failed to connect to bus: No medium found"
IN_A_SCOPE = "systemd-run --user --scope --quiet -- "

Launch = Callable[[str], Awaitable[tuple[bool, str]]]


class Machine:
    """A computer whose `codex` and `systemd-run` write down how they are called."""

    def __init__(self, home: Path) -> None:
        self.proc = home / "proc"
        self.programs = home / "bin"
        self.calls = home / "calls.txt"
        self.codex = str(self.programs / "codex")
        self.programs.mkdir()
        self.has("codex", f"echo '{STARTED}'")
        self.has("systemd-run", 'while [ "$1" != -- ]; do shift; done; shift; exec "$@"')

    def has(self, name: str, does: str) -> None:
        program = self.programs / name
        called = f'echo "{name} $*" >> "{self.calls}"'
        program.write_text(f"#!/bin/sh\n{called}\n{does}\n", encoding="utf-8")
        program.chmod(0o755)

    def runs_us_in(self, group: str) -> None:
        ours = self.proc / str(os.getpid())
        ours.mkdir(parents=True)
        (ours / "cgroup").write_text(group, encoding="utf-8")

    @property
    def called(self) -> list[str]:
        lines = self.calls.read_text(encoding="utf-8").splitlines()
        return [line.replace(f"{self.programs}/", "") for line in lines]


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Machine:
    machine = Machine(tmp_path)
    monkeypatch.setattr(server_process, "PROC", machine.proc)
    monkeypatch.setenv("PATH", str(machine.programs))
    return machine


@pytest.mark.parametrize(
    ("launch", "command"),
    [
        pytest.param(control.start, "app-server daemon start", id="start"),
        pytest.param(control.restart, "app-server daemon restart", id="restart"),
        # `rc-client codex setup`, which a person may type into a device terminal.
        pytest.param(control.bootstrap, "app-server daemon bootstrap", id="bootstrap"),
    ],
)
async def test_the_app_server_gets_a_scope_of_its_own(
    machine: Machine, launch: Launch, command: str
) -> None:
    machine.runs_us_in(SERVICE)
    assert await launch(machine.codex) == (True, "started")
    assert machine.called == [f"{IN_A_SCOPE}codex {command}", f"codex {command}"]


@pytest.mark.parametrize(
    "group",
    [
        pytest.param(None, id="macOS"),
        pytest.param("0::/\n", id="container"),
        # Nothing ends the group with the client, and the user's systemd may end at the logout,
        # which the client outlives.
        pytest.param(f"{USER}/session-3.scope\n", id="login session"),
        pytest.param(f"{USER}/user@1000.service/app.slice/tmux-7.scope\n", id="terminal"),
        pytest.param("0::/system.slice/rc-client.service\n", id="service of the system"),
    ],
)
async def test_a_client_that_is_no_service_of_the_user_starts_it_as_it_is(
    machine: Machine, group: str | None
) -> None:
    if group is not None:
        machine.runs_us_in(group)
    assert await control.start(machine.codex) == (True, "started")
    assert machine.called == ["codex app-server daemon start"]


async def test_a_machine_without_systemd_run_starts_it_as_it_is(machine: Machine) -> None:
    machine.runs_us_in(SERVICE)
    (machine.programs / "systemd-run").unlink()
    assert await control.start(machine.codex) == (True, "started")
    assert machine.called == ["codex app-server daemon start"]


async def test_where_no_scope_can_be_had_it_is_started_all_the_same(machine: Machine) -> None:
    machine.runs_us_in(SERVICE)
    machine.has("systemd-run", f"echo '{NO_MANAGER}' >&2; exit 1")
    assert await control.start(machine.codex) == (True, "started")
    assert len(machine.called) == 2
    assert machine.called[1] == "codex app-server daemon start"


async def test_what_is_told_of_a_failure_is_what_codex_said(machine: Machine) -> None:
    machine.runs_us_in(SERVICE)
    machine.has("systemd-run", f"echo '{NO_MANAGER}' >&2; exit 1")
    machine.has("codex", "echo 'managed standalone Codex install not found' >&2; exit 1")
    ok, detail = await control.start(machine.codex)
    assert (ok, detail) == (False, "managed standalone Codex install not found")


async def test_what_starts_no_app_server_needs_no_scope(machine: Machine) -> None:
    machine.runs_us_in(SERVICE)
    await control.version(machine.codex)
    assert machine.called == ["codex app-server daemon version"]
