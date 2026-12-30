"""Find the live `claude` process that owns a transcript.

Detection is process-scan first because an idle Claude TUI does not keep its
transcript file open. An incomplete scan means "unknown owner", which callers
must treat as read-only rather than as "nobody".

The same look at the process table finds the device's own pseudo-terminal
proxies that were left behind when their window was closed, and the CLIs that
were left behind when their proxy was killed (A72).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ...channel.paths import pty_module
from ...channel.shim import CHANNEL_FLAG, CHANNEL_VALUE
from ...procscan import (
    Proc,
    descendants,
    process_cwds,
    process_start,
    process_uid,
    scan_processes,
    terminate,
)
from ...rounds import own_thread
from . import live

_RESUME_FLAGS = {"--resume", "-r", "--session-id"}
_BACKGROUND_MARKERS = ("daemon", "bg-pty-host", "bg-spare", "app-server", "mcp")
# How the names of the programs begin that run Claude Code's script: `nodejs` and `node22` do too.
_INTERPRETERS = ("node", "bun", "deno")
# What `rc-client` is called by in the device's own command lines (`channel/paths.entrypoint`).
_RC_CLIENT = {"rc-client", "rc_client.cli"}
# What Claude Code's own record gives as the entrypoint of a CLI somebody started at a terminal.
TERMINAL_ENTRYPOINT = "cli"


@dataclass(slots=True)
class Holder:
    pid: int
    identity: tuple[int, str]
    # The session this process is in: where Claude Code's own record of it says, when it has one
    # that is the process's own, and otherwise the one its argv resumed.
    session_id: str | None
    cwd: str | None
    # Started through the device's own shim, so it loads the channel and names
    # the session it is running the moment its bridge registers; one that runs
    # on in the background has that bridge in it too. Guessing for one of these
    # is never needed, and in the second before it registers it is always wrong.
    attachable: bool = False
    # When Claude Code wrote the record that named `session_id`, in milliseconds since the epoch;
    # 0 when no record did.
    recorded_at: int = 0


@dataclass(frozen=True, slots=True)
class SessionRef:
    """One session `assign` may find a terminal process for.

    `pid` and `identity` are what the device already knows about that session's
    process, from a channel bridge that registered it or from the previous scan.
    """

    session_id: str
    cwd: str | None = None
    pid: int | None = None
    identity: tuple[int, str] | None = None


def _real(path: str | None) -> str:
    return os.path.realpath(path) if path else ""


@dataclass(slots=True)
class HolderScan:
    holders: list[Holder]
    complete: bool
    # The device's own pseudo-terminal proxies whose person's terminal is gone (A72).
    abandoned: tuple[Proc, ...] = ()
    # The CLIs whose proxy is gone, which may have been stopped with it (A72).
    orphaned: tuple[Proc, ...] = ()

    def assign(self, sessions: Sequence[SessionRef]) -> dict[str, Holder]:
        """Match sessions to terminal processes, each process to one session at most.

        A process is claimed by name first: the session id Claude Code's own
        record gives it or its argv resumed, or the pid a channel bridge
        registered for a session. Those are the only facts that identify which
        conversation a process is in. The working directory is a last resort
        and never decides between candidates — several sessions share a
        directory all the time, and handing the same process to every one of
        them made every one of them look like the session the terminal was
        actually running.
        """
        found: dict[str, Holder] = {}
        taken: set[int] = set()
        for ref in sessions:
            self._take(found, taken, ref.session_id, self._named(ref.session_id, taken))
        for ref in sessions:
            if ref.session_id not in found:
                self._take(found, taken, ref.session_id, self._known(ref, taken))
        self._take_by_cwd(sessions, found, taken)
        return found

    @staticmethod
    def _take(
        found: dict[str, Holder], taken: set[int], session_id: str, holder: Holder | None
    ) -> None:
        if holder is None:
            return
        found[session_id] = holder
        taken.add(holder.pid)

    def _named(self, session_id: str, taken: set[int]) -> Holder | None:
        """A process whose argv says which session it resumed."""
        return next(
            (
                holder
                for holder in self.holders
                if holder.session_id == session_id and holder.pid not in taken
            ),
            None,
        )

    def _known(self, ref: SessionRef, taken: set[int]) -> Holder | None:
        """The process this session was already paired with, if it is still there.

        The identity guard is what makes a recycled pid a miss rather than a
        stranger: macOS start times have one-second granularity, so the pair is
        only as good as both halves of it.
        """
        if ref.pid is None or ref.pid in taken:
            return None
        return next(
            (
                holder
                for holder in self.holders
                if holder.pid == ref.pid
                and (ref.identity is None or holder.identity == ref.identity)
            ),
            None,
        )

    def _take_by_cwd(
        self, sessions: Sequence[SessionRef], found: dict[str, Holder], taken: set[int]
    ) -> None:
        """The last resort, taken only where the pairing is the only one possible."""
        free = [
            holder
            for holder in self.holders
            if holder.session_id is None
            and not holder.attachable
            and holder.pid not in taken
            and holder.cwd
        ]
        waiting = [ref for ref in sessions if ref.session_id not in found and ref.cwd]
        for directory in {_real(holder.cwd) for holder in free}:
            here = [holder for holder in free if _real(holder.cwd) == directory]
            mine = [ref for ref in waiting if _real(ref.cwd) == directory]
            if len(here) == 1 and len(mine) == 1:
                self._take(found, taken, mine[0].session_id, here[0])


def _is_background(argv: list[str]) -> bool:
    """True for the helper processes Claude Code spawns, never for a TUI.

    The word right after the program names one, and only as a whole: the device's own shim starts
    a CLI with `--mcp-config <path>`. A later word can be one of the person's prompt, which a
    command line read from `ps` does not hold together.
    """
    program = _program_at(argv) or 0
    after = "".join(argv[program + 1 : program + 2])
    return after.lstrip("-").split("=", 1)[0] in _BACKGROUND_MARKERS


def _is_attachable(argv: list[str]) -> bool:
    """True when the device's shim started this CLI, so it will name itself."""
    for index, token in enumerate(argv):
        if token == f"{CHANNEL_FLAG}={CHANNEL_VALUE}":
            return True
        if token == CHANNEL_FLAG and argv[index + 1 : index + 2] == [CHANNEL_VALUE]:
            return True
    return False


def _program_at(argv: list[str]) -> int | None:
    """Which of these words is Claude Code as the program that runs, or None when none is.

    It is the first word, an interpreter's script, or the end of a path with spaces in it, which
    a command line read from `ps` splits, so that its first word is no program there is. An
    argument of another program is not: `npm exec @anthropic-ai/claude-code`, `tmux new claude`
    and `/bin/bash ./claude` are what somebody started it from.
    """
    for at, token in enumerate(argv[:3]):
        base = os.path.basename(token)
        if base in {"claude", "claude-code"} or (base == "cli.js" and "claude" in token):
            path = "/" in token and token[0] not in "-@"
            script = os.path.basename(argv[0]).startswith(_INTERPRETERS)
            split = argv[0].startswith("/") and token[0] != "/" and not os.path.isfile(argv[0])
            return at if at == 0 or (path and (script or split)) else None
    return None


def runs_claude(proc: Proc) -> bool:
    """Whether this process runs Claude Code, be it a CLI or one of its helper processes."""
    return _program_at(proc.argv) is not None


def looks_like_claude(proc: Proc) -> bool:
    return runs_claude(proc) and not _is_background(proc.argv)


def _is_bridge(argv: list[str]) -> bool:
    """Whether this command line is the device's channel bridge: `rc-client channel`."""
    called = any(os.path.basename(word) in _RC_CLIENT for word in argv[:-1])
    return called and argv[-1] == "channel"


def _in_background(
    proc: Proc, procs: Sequence[Proc], records: Mapping[int, live.LiveRecord]
) -> bool:
    """Whether Claude Code runs a session on in this process, with the device's bridge in it (A72).

    Its own record says the first. The bridge is a child of the CLI for as long as that runs, and
    dials back when it is not connected. With none there is no way into the CLI from here, and
    nobody at it either: its session is as free to go on with as any whose window was closed.
    """
    record = live.verified(records, proc.pid, proc.start)
    if record is None or not record.background:
        return False
    return any(child.ppid == proc.pid and _is_bridge(child.argv) for child in procs)


def started_at_a_terminal(proc: Proc, entrypoint: str) -> bool:
    """Whether somebody started this CLI at a terminal, which may be gone by now.

    `entrypoint` is what Claude Code's own record of the process says, and decides where it says
    anything: a CLI an IDE runs in a panel names another one. Without it the CLI has to be on a
    terminal, or to have been started by the device's shim, which steps aside anywhere else.
    """
    if entrypoint:
        return entrypoint == TERMINAL_ENTRYPOINT
    return proc.has_tty or _is_attachable(proc.argv)


def _is_proxy(argv: list[str]) -> bool:
    """Whether this command line is the shim's pseudo-terminal proxy: `python -m <module> …`.

    What the proxy runs comes after its own arguments, so only the interpreter's `-m` counts, the
    first there is. Its path may hold spaces, which a command line read from `ps` does not mark.
    """
    if "-m" not in argv:
        return False
    at = argv.index("-m")
    interpreter = os.path.basename(" ".join(argv[:at])).lower()
    return interpreter.startswith("python") and argv[at + 1 : at + 2] == [pty_module()]


def _is_systemd(argv: list[str]) -> bool:
    return bool(argv) and os.path.basename(argv[0]) == "systemd"


def _the_system(procs: list[Proc]) -> set[int]:
    """Who a process is left to when its parent has ended, by pid.

    That is the system's first process, or on Linux the person's own `systemd`.
    """
    return {1, *(proc.pid for proc in procs if _is_systemd(proc.argv))}


def _abandoned_proxies(procs: list[Proc], system: set[int]) -> tuple[Proc, ...]:
    """The proxies whose window has been closed: with no terminal, and left to the system.

    The shim starts one only from a terminal, so one that has none has lost it.
    """
    return tuple(
        proc for proc in procs if not proc.has_tty and proc.ppid in system and _is_proxy(proc.argv)
    )


def _orphaned_clis(clis: list[Proc], system: set[int]) -> tuple[Proc, ...]:
    """The CLIs whose proxy has ended before them: started by the shim, and left to the system."""
    return tuple(cli for cli in clis if cli.ppid in system and _is_attachable(cli.argv))


def _session_from_argv(argv: list[str]) -> str | None:
    for index, token in enumerate(argv):
        if token in _RESUME_FLAGS and index + 1 < len(argv):
            candidate = argv[index + 1]
            if not candidate.startswith("-"):
                return candidate
        for flag in _RESUME_FLAGS:
            if token.startswith(f"{flag}="):
                return token.split("=", 1)[1]
    return None


async def scan_holders(exclude_pids: set[int] | None = None, *, cwds: bool = True) -> HolderScan:
    """Every terminal CLI there is, and what each says about itself.

    One that Claude Code runs on in the background counts too, while the device's bridge is in it.
    `cwds` is whether to ask for their working directories, which costs a second helper process;
    a caller that wants to know who holds which session has no use for them.
    """
    scan = await scan_processes()
    if not scan.complete:
        return HolderScan(holders=[], complete=False)
    # Our own agent children look exactly like a terminal CLI, so exclude the
    # whole daemon subtree rather than just this process.
    excluded = set(exclude_pids or set()) | descendants(scan.procs, os.getpid())
    claudes = [proc for proc in scan.procs if proc.pid not in excluded and runs_claude(proc)]
    records = await own_thread("claude-records", live.read_records) if claudes else {}
    background = {proc.pid for proc in claudes if _in_background(proc, scan.procs, records)}
    candidates = [
        proc for proc in claudes if proc.pid in background or not _is_background(proc.argv)
    ]
    directories: dict[int, str] = {}
    complete = True
    if cwds:
        directories, complete = await process_cwds([proc.pid for proc in candidates])
    holders: list[Holder] = []
    for proc in candidates:
        record = live.verified(records, proc.pid, proc.start)
        holders.append(
            Holder(
                pid=proc.pid,
                identity=proc.identity,
                session_id=record.session_id if record else _session_from_argv(proc.argv),
                cwd=directories.get(proc.pid),
                attachable=proc.pid in background or _is_attachable(proc.argv),
                recorded_at=record.updated_at if record else 0,
            )
        )
    system = _the_system(scan.procs)
    return HolderScan(
        holders=holders,
        complete=complete,
        abandoned=_abandoned_proxies(scan.procs, system),
        orphaned=_orphaned_clis(candidates, system),
    )


async def release_holder(pid: int, identity: tuple[int, str]) -> bool:
    """SIGTERM the exact terminal process so the session can be resumed."""
    return await terminate(pid, identity, expect=looks_like_claude)


async def hang_up(proxy: Proc) -> bool:
    """End one abandoned proxy, once it is known to be the same process and this user's.

    SIGKILL, because a proxy forwards or ignores every other signal and holds nothing that could
    be lost. The CLI in it is not signalled: with the proxy its terminal goes, the kernel tells
    it so, and it leaves by itself, as it does when a window closes without the device.
    """
    return await _signal(proxy, signal.SIGKILL)


async def wake(cli: Proc) -> bool:
    """Continue one CLI whose proxy is gone, checked in the same way, in case it is stopped.

    Only once it goes on does it hear that its terminal went with the proxy, and leave by itself.
    Linux continues it as the terminal goes. macOS does not, and nobody else is left who would. One
    that is not stopped takes no notice.
    """
    return await _signal(cli, signal.SIGCONT)


async def _signal(proc: Proc, number: signal.Signals) -> bool:
    """Signal this very process, if it is still there and this user's."""
    if await process_start(proc.pid) != proc.start:
        return False
    if await asyncio.to_thread(process_uid, proc.pid) != os.getuid():
        return False
    with contextlib.suppress(OSError):
        os.kill(proc.pid, number)
        return True
    return False
