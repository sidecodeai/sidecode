"""One client after another over the same registry, and the Claude Code that outlives them (A86).

A `Run` is the client from its start to its stop, in the daemon's order: the hub, the mirror and the
channel socket, which is a real one. A `Terminal` is a Claude Code in a terminal with the processes
it has beside it: its bridge, which dials whatever client there is with the code the real bridge
uses, its hooks, and the proxy of its terminal. It writes its transcript as Claude Code does.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude import holders as claude_holders
from rc_client.agents.claude import transcripts
from rc_client.agents.claude.holders import Holder, HolderScan
from rc_client.agents.claude.transcripts import TranscriptInfo
from rc_client.agents.codex import rollouts
from rc_client.agents.grok import sessions as grok_sessions
from rc_client.channel import hook as question_hook
from rc_client.channel import link as bridge_link
from rc_client.channel import paths, turnhook, wire
from rc_client.channel.link import DaemonLink
from rc_client.models import AgentInfo, Choice
from rc_client.registry import Registry
from rc_client.sessions import agents_at_work, carry_over, shared
from rc_client.sessions import hub as hub_module
from rc_client.sessions import mirror as mirror_module
from rc_client.sessions.attach import AttachServer
from rc_client.sessions.hub import SessionEntry, SessionHub
from rc_client.sessions.mirror import MirrorService

VERSION = "2.1.358"
TURN_KINDS = ("turn_started", "turn_completed")


def agents() -> list[AgentInfo]:
    """Claude Code, which a client is attached to in a terminal, and Codex on its app-server."""
    claude = AgentInfo(
        agent="claude",
        available=True,
        path="/bin/claude",
        models=[Choice("default", "Default")],
        default_model="default",
        capabilities=["takeover", "interrupt", "queue", "attachments", "history"],
        attach="channel",
        attach_ready=True,
        shared_interrupt=True,
        shared_attachments=True,
    )
    codex = AgentInfo(
        agent="codex",
        available=True,
        path="/bin/codex",
        models=[Choice("default", "Default")],
        default_model="default",
        capabilities=["takeover", "interrupt", "queue", "history"],
    )
    return [claude, codex]


async def until(ready: Callable[[], Any], what: str = "", timeout: float = 5.0) -> Any:
    """What `ready` says once that is true of anything."""
    deadline = time.monotonic() + timeout
    while not (said := ready()):
        assert time.monotonic() < deadline, f"waited for nothing: {what or ready}"
        await asyncio.sleep(0.005)
    return said


class Machine:
    """The computer both clients run on: the terminals, and what the process table says of them."""

    def __init__(self, folder: Path, sockets: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.folder = folder
        self.socket = sockets / "channel.sock"
        self.terminals: dict[int, Terminal] = {}
        self.runs: list[Run] = []
        for name, value in (("FIRST_BACKOFF", 0.01), ("MAX_BACKOFF", 0.02)):
            monkeypatch.setattr(bridge_link, name, value)
        for name, value in (("NEXT_DAEMON", 0.5), ("REDIAL", 0.01), ("HELD", 0.1)):
            monkeypatch.setattr(question_hook, name, value)
        monkeypatch.setattr(paths, "socket_path", lambda: self.socket)
        for name, value in (("TAIL_INTERVAL", 0.01), ("SCAN_INTERVAL", 0.05)):
            monkeypatch.setattr(mirror_module, name, value)
        for name, value in (("EXIT_SETTLE", 0.05), ("EXIT_WATCH", 0.05), ("BRIDGE_POLL", 0.005)):
            monkeypatch.setattr(hub_module, name, value)
        for name, value in (("POLL", 0.005), ("SERVICE_POLL", 0.01)):
            monkeypatch.setattr(carry_over, name, value)
        for name, value in (("LATE_PROMPTS", 0.1), ("READER_POLL", 0.005)):
            monkeypatch.setattr(shared, name, value)
        for module in (agents_at_work, shared):
            monkeypatch.setattr(module, "AGENT_HANDOFF", 0.1)
        monkeypatch.setattr(transcripts, "discover", lambda *args: self._transcripts())
        monkeypatch.setattr(transcripts, "find_transcript", self._transcript_of)
        monkeypatch.setattr(rollouts, "discover", lambda *args: [])
        monkeypatch.setattr(grok_sessions, "discover", lambda *args: [])
        monkeypatch.setattr(mirror_module, "scan_holders", self._holders)
        monkeypatch.setattr(claude_holders, "scan_holders", self._holders)

    def _transcripts(self) -> list[TranscriptInfo]:
        found = []
        for terminal in self.terminals.values():
            stat = terminal.transcript.stat()
            found.append(
                TranscriptInfo(
                    session_id=terminal.session_id,
                    path=str(terminal.transcript),
                    cwd=terminal.cwd,
                    size=stat.st_size,
                    mtime=stat.st_mtime,
                )
            )
        return found

    def _transcript_of(self, session_id: str) -> str | None:
        for terminal in self.terminals.values():
            if terminal.session_id == session_id:
                return str(terminal.transcript)
        return None

    async def _holders(self, **_: Any) -> HolderScan:
        alive = [
            Holder(pid=pid, identity=(pid, each.started), session_id=each.session_id, cwd=each.cwd)
            for pid, each in self.terminals.items()
            if not each.ended.is_set()
        ]
        return HolderScan(holders=alive, complete=True)

    async def started(self, pid: int) -> str | None:
        terminal = self.terminals.get(pid)
        return None if terminal is None or terminal.ended.is_set() else terminal.started

    async def over(self, pid: int, timeout: float) -> bool:
        """Whether the process ends within `timeout`, as the kernel tells the hub."""
        terminal = self.terminals.get(pid)
        if terminal is None:
            return True
        try:
            await asyncio.wait_for(terminal.ended.wait(), timeout)
        except TimeoutError:
            return False
        return True

    def terminal(self, session_id: str = "sess-1", pid: int = 4242) -> Terminal:
        terminal = self.terminals[pid] = Terminal(self, session_id, pid)
        return terminal

    async def client(self, **settings: Any) -> Run:
        """Start the next client."""
        run = Run(self, **settings)
        self.runs.append(run)
        await run.start()
        return run

    async def close(self) -> None:
        for run in self.runs:
            await run.stop()
        for terminal in self.terminals.values():
            await terminal.hang_up()


class Terminal:
    """A Claude Code at work in a terminal, which knows nothing of any client coming or going."""

    def __init__(self, machine: Machine, session_id: str, pid: int) -> None:
        self.machine, self.session_id, self.pid = machine, session_id, pid
        self.started = "Tue Nov 17 09:00:00 2026"
        self.cwd = str(machine.folder / "repo")
        project = machine.folder / "projects" / "repo"
        project.mkdir(parents=True, exist_ok=True)
        self.transcript = project / f"{session_id}.jsonl"
        self.transcript.touch()
        self.ended = asyncio.Event()
        # What reached the CLI: the messages injected, by their ids, the verdicts of its cards, and
        # the keys typed in its terminal.
        self.injected: list[tuple[str, str]] = []
        self.verdicts: list[tuple[str, str]] = []
        self.typed: list[str] = []
        self.screen = ""
        self.on_keys: Callable[[str], None] = lambda keys: None
        # For how long nobody has touched its keyboard.
        self.idle_for = 60.0
        self.link = DaemonLink(machine.socket, self._hears)
        self.proxy = DaemonLink(machine.socket, self._shows)

    async def _hears(self, message: dict[str, Any]) -> None:
        if message["type"] == wire.INJECT:
            self.injected.append((message["message_id"], message["text"]))
            self.link.send(wire.injected(message["message_id"]))
        elif message["type"] == wire.PERMISSION:
            self.verdicts.append((message["request_id"], message["behavior"]))

    async def _shows(self, message: dict[str, Any]) -> None:
        """The proxy's side, which types and reads the screen for the client."""
        asked = str(message.get("id") or "")
        if message["type"] == wire.KEYS:
            self.typed.append(message["data"])
            self.on_keys(message["data"])
            self.proxy.send(wire.typed(asked, 0, self.idle_for))
        elif message["type"] == wire.SCREEN:
            self.proxy.send(wire.screen(asked, self.screen, 0, self.idle_for))
        elif message["type"] == wire.STATE:
            self.proxy.send(wire.state(asked, 0, self.idle_for))

    def dial(self, *, proxy: bool = True) -> None:
        """Its bridge looks for a client from now on, and for the next one when that goes.

        So does the proxy of the terminal, where the device's shim started the CLI.
        """
        self.link.register(wire.register(self.session_id, self.cwd, self.pid, VERSION))
        self.link.start()
        if proxy:
            self.proxy.register(wire.pty_register(self.pid, tool_batch=True))
            self.proxy.start()

    async def hang_up(self) -> None:
        await self.link.stop()
        await self.proxy.stop()

    async def ends(self) -> None:
        """The CLI exits, and its bridge with it."""
        self.ended.set()
        await self.hang_up()

    def write(self, *rows: dict[str, Any]) -> None:
        append(self.transcript, rows)

    def subagent_writes(self, agent_id: str, *rows: dict[str, Any]) -> None:
        append(self.transcript.with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl", rows)

    def asks_leave(self, request_id: str, command: str) -> None:
        """A permission prompt, which Claude Code relays over its bridge."""
        asked = {
            "request_id": request_id,
            "tool_name": "Bash",
            "description": command,
            "input_preview": json.dumps({"command": command}),
        }
        self.link.send(wire.permission_request(asked))

    def asks(
        self, tool: str, tool_input: dict[str, Any], *, named: bool = True
    ) -> asyncio.Task[dict[str, Any] | None]:
        """The hook behind a question or a plan, which runs until somebody has answered it.

        One of a client from before A86 gives no name to what it asks.
        """
        said = {"session_id": self.session_id, "cwd": self.cwd}
        frame = question_hook.question_frame(said | {"tool_name": tool, "tool_input": tool_input})
        assert frame is not None
        if not named:
            del frame["id"]
        return asyncio.create_task(asyncio.to_thread(question_hook.ask, frame))

    async def hook(self, event: str, **payload: Any) -> dict[str, Any] | None:
        """One of its turn hooks, as the process of its own that runs for it."""
        said = {"hook_event_name": event, "session_id": self.session_id, **payload}
        frame = turnhook.frame(said)
        assert frame is not None, event
        frame["deadline"] = time.time() + 1.0
        path = str(self.machine.socket)
        with contextlib.suppress(OSError):
            return await asyncio.to_thread(turnhook.ask, path, frame, time.monotonic() + 1.0)
        return None


class Run:
    """One client, from its start to its stop."""

    def __init__(self, machine: Machine, **settings: Any) -> None:
        self.machine = machine
        self.frames: list[dict[str, Any]] = []
        self.registry = Registry(machine.folder / "state.sqlite3")
        self.hub = SessionHub(self.registry, self._publish, "dev-1", agents)
        self.hub.process_start = machine.started
        self.hub.process_ended = machine.over
        self.hub.carry_over.dial_wait = settings.pop("dial_wait", 3.0)
        self.hub.carry_over.service_wait = settings.pop("service_wait", 3.0)
        assert not settings
        self.attach = AttachServer(machine.socket, self.hub)
        self.hub.ptys = self.attach.ptys
        self.mirror = MirrorService(self.hub)
        # What the first hello says of every session, before anything has dialled.
        self.said: dict[str, dict[str, Any]] = {}
        self.runs = False

    async def _publish(self, frame: dict[str, Any]) -> None:
        self.frames.append(json.loads(json.dumps(frame)))

    async def start(self) -> None:
        self.runs = True
        self.hub.load()
        await self.hub.take_up()
        self.said = self.sessions()
        await self.attach.start()
        self.mirror.start()

    async def stop(self) -> None:
        """Stop in the order of `Daemon._stop_parts`."""
        if not self.runs:
            return
        self.hub.begin_close()
        await self.hub.come_to_rest()
        await self.mirror.stop()
        await self.attach.stop()
        self.hub.write_down()
        said = len(self.frames)
        going_on = {
            name for name, entry in self.hub.entries.items() if self.hub.written_down(entry)
        }
        await self._let_go()
        late = [frame for frame in self.frames[said:] if _session_of(frame) in going_on]
        assert late == [], "the record says something else"

    async def die(self) -> None:
        """The process is killed: nothing is written down, and its sockets close."""
        self.hub.write_down = lambda: None  # type: ignore[method-assign]
        await self.stop()

    async def _let_go(self) -> None:
        self.runs = False
        await self.hub.close()
        self.hub.sign_off()
        self.registry.close()

    # ------------------------------------------------------------ what is shown

    def sessions(self) -> dict[str, dict[str, Any]]:
        """The sessions as a hello lists them now."""
        return {name: entry.session.to_dict() for name, entry in self.hub.entries.items()}

    def entry(self, session_id: str = "sess-1") -> SessionEntry:
        return self.hub.entry(session_id)

    async def attached(self, session_id: str = "sess-1") -> SessionEntry:
        """The session, once its CLI's bridge has dialled this client."""

        def dialled() -> bool:
            entry = self.hub.entries.get(session_id)
            return entry is not None and entry.shared is not None and not entry.shared.away

        await until(dialled, "the bridge")
        return self.entry(session_id)

    def events(self, *kinds: str) -> list[dict[str, Any]]:
        """What the apps were told, in order."""
        return [
            frame["event"]
            for frame in self.frames
            if frame.get("type") == "session.event" and frame["event"]["kind"] in kinds
        ]

    def updates(self) -> list[dict[str, Any]]:
        """Every summary of a session this client has sent."""
        return [frame["session"] for frame in self.frames if frame["type"] == "session.updated"]


def _session_of(frame: dict[str, Any]) -> str:
    return str(frame.get("session_id") or (frame.get("session") or {}).get("session_id") or "")


# ------------------------------------------------------- what the tests share


async def idle(machine: Machine) -> tuple[Terminal, Run]:
    """A CLI at its prompt, attached to the first client."""
    terminal = machine.terminal()
    first = await machine.client()
    terminal.dial()
    await first.attached()
    return terminal, first


async def at_work(machine: Machine, *, hooks: bool = True) -> tuple[Terminal, Run]:
    """A CLI in the middle of a turn, with a command running, attached to the first client.

    One without hooks is from before them: its transcript alone says that it is at work.
    """
    terminal, first = await idle(machine)
    if hooks:
        await terminal.hook("UserPromptSubmit", prompt="mend the tests")
    terminal.write(prompt("mend the tests", "u1"), call("toolu_1", "pytest -q"))
    await until(lambda: first.events("tool_call"), "the command")
    await until(lambda: first.entry().session.state == "running", "the turn")
    return terminal, first


def cards(run: Run, kind: str) -> list[tuple[str, str]]:
    """Every word this client has said about the cards of this kind: which one, and its status."""
    return [(event["request_id"], event["status"]) for event in run.events(kind)]


async def send(run: Run, request_id: str, text: str, **extra: Any) -> dict[str, Any]:
    params = {"id": request_id, "session_id": "sess-1", "text": text, **extra}
    said: dict[str, Any] = await asyncio.wait_for(run.hub.send(params), timeout=10)
    return said


def taken(terminal: Terminal) -> list[str]:
    """The messages the CLI was given, in order."""
    return [text for _, text in terminal.injected]


async def turn_over(terminal: Terminal, uuid: str) -> None:
    terminal.write(words("Done.", uuid))
    await terminal.hook("Stop")


def endings(run: Run) -> list[str]:
    return [event["stop_reason"] for event in run.events("turn_completed")]


# ------------------------------------------------------------------ the rows


def append(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


def prompt(text: str, uuid: str) -> dict[str, Any]:
    return {
        "type": "user",
        "uuid": uuid,
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": text},
    }


def words(text: str, uuid: str, *, ends: bool = True) -> dict[str, Any]:
    message = {
        "id": f"msg_{uuid}",
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn" if ends else "tool_use",
    }
    return {"type": "assistant", "uuid": uuid, "message": message}


def call(call_id: str, command: str) -> dict[str, Any]:
    use = {"type": "tool_use", "id": call_id, "name": "Bash", "input": {"command": command}}
    message = {"id": f"msg_{call_id}", "content": [use], "stop_reason": "tool_use"}
    return {"type": "assistant", "uuid": f"row-{call_id}", "message": message}


def result(call_id: str, output: str) -> dict[str, Any]:
    block = {"type": "tool_result", "tool_use_id": call_id, "content": output}
    return {
        "type": "user",
        "uuid": f"result-{call_id}",
        "message": {"role": "user", "content": [block]},
    }


def delivered(message_id: str, text: str, uuid: str) -> dict[str, Any]:
    """The row of an injected message, which starts a turn."""
    content = f'<channel source="rc" origin="app" message_id="{message_id}">\n{text}\n</channel>'
    return {
        "type": "user",
        "uuid": uuid,
        "isMeta": True,
        "origin": {"kind": "channel", "server": "rc"},
        "message": {"role": "user", "content": content},
    }
