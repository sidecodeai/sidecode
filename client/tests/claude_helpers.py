"""Stand-ins for Claude Code as the SDK runs it, and one session that uses them."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    CLIConnectionError,
    ResultMessage,
    SystemMessage,
    TextBlock,
    UserMessage,
)

from rc_client.agents.base import undelivered
from rc_client.agents.claude import adapter, plugin
from rc_client.agents.claude.adapter import ClaudeRunner
from rc_client.errors import ErrorCode, RcError
from rc_client.models import AgentInfo, Session
from tests.past_helpers import Device

RESTARTING = "restarting Claude to apply the new effort level"
AGAIN = "starting Claude again"
GIVING_UP = "the agent did not stop in time; reconnecting"
ENDED = "the Claude session ended unexpectedly"

type Request = dict[str, Any]
type Answers = Callable[[Cli, Request], Request]
type Moment = Callable[[], Awaitable[Any]]


def too_slow(request: str = "initialize") -> Exception:
    """What the SDK raises when the CLI does not answer in time."""
    failure = Exception(f"Control request timeout: {request}")
    failure.__cause__ = TimeoutError()
    return failure


def lost(reason: str, code: ErrorCode = "agent_unavailable") -> tuple[str, str]:
    """The row below a message that did not arrive."""
    return ("notice", undelivered(RcError(code, reason)))


class Query:
    """The SDK's private query object, as far as a control request goes."""

    def __init__(self, cli: Cli) -> None:
        self.cli = cli

    async def _send_control_request(self, request: Request, timeout: float = 60.0) -> Request:
        await self.cli.reads()
        if request["subtype"] == "interrupt":
            await self.cli.interrupt()
            return {"still_queued": [self.cli.names[words] for words in self.cli.queued]}
        return self.cli.device.answers(self.cli, request)


class Cli:
    """Stands in for `ClaudeSDKClient` and the CLI it started at one level."""

    def __init__(self, device: Claudes, options: Any) -> None:
        self.device = device
        self.options = options
        self.level = options.effort
        self.prompts: list[str] = []
        # The name each prompt was written with, by its words.
        self.names: dict[str, str] = {}
        # Those it has not begun with, and those it was asked to drop again.
        self.queued: list[str] = []
        self.recalled: list[str] = []
        self.interrupts = 0
        self.broken = False
        # Whether it hangs with a full pipe, and how much was written to it since.
        self.hangs = False
        self.unread = 0
        self._over = asyncio.Event()
        self._query: Query | None = None
        self._messages: asyncio.Queue[Any] = asyncio.Queue()
        self._failure: Exception | None = None

    @property
    def runs(self) -> bool:
        return self._query is not None

    async def connect(self) -> None:
        failure = self.device.failures.pop(0) if self.device.failures else None
        if failure is not None:
            raise failure
        if self.device.while_starting is not None:
            await self.device.while_starting()
        self._query = Query(self)

    async def disconnect(self) -> None:
        if self.device.while_ending is not None:
            await self.device.while_ending()
        self._query = None
        self._over.set()

    async def reads(self) -> None:
        """What is written to one that hangs waits in the pipe until the process has ended."""
        if self.hangs:
            self.unread += 1
            await self._over.wait()
            raise CLIConnectionError("Failed to write to process stdin")

    async def query(self, prompt: str | AsyncIterable[dict[str, Any]]) -> None:
        if self._query is None or self.broken:
            raise CLIConnectionError("Not connected. Call connect() first.")
        await self.reads()
        if isinstance(prompt, str):
            self.prompts.append(prompt)
            return
        async for row in prompt:
            words = row["message"]["content"]
            self.prompts.append(words)
            self.names[words] = row["uuid"]
            self.queued.append(words)
            if self.device.eager:
                self.begins()
                self.takes(words)

    async def interrupt(self) -> None:
        """Heard, and nothing more: a test says when the turn ends."""
        self.interrupts += 1

    async def get_context_usage(self) -> dict[str, Any]:
        return {}

    async def get_server_info(self) -> dict[str, Any]:
        if self._query is None:
            raise CLIConnectionError("Not connected. Call connect() first.")
        return {"commands": [{"name": "compact", "description": "", "argumentHint": ""}]}

    def system(self, subtype: str, **data: Any) -> None:
        row = {"type": "system", "subtype": subtype, "session_id": "s1", **data}
        self._messages.put_nowait(SystemMessage(subtype=subtype, data=row))

    def begins(self, *, by_itself: bool = False) -> None:
        """A turn of the CLI's opens, for all that was queued or `by_itself`."""
        if not by_itself:
            self.queued.clear()
        self.system("init")

    def looks_at(self, words: str) -> None:
        """A `UserPromptSubmit` hook of the person's runs for a prompt, and no row says so."""
        if words in self.queued:
            self.queued.remove(words)

    def takes(self, words: str, read: str | None = None) -> None:
        """It names a prompt it was sent; `read` is what it became together with others."""
        self.looks_at(words)
        self._messages.put_nowait(UserMessage(content=read or words, uuid=self.names[words]))

    def refuses(self, words: str, reason: str) -> None:
        """Such a hook stopped the prompt."""
        self.looks_at(words)
        line = f"UserPromptSubmit operation blocked by hook:\n{reason}\n\nOriginal prompt: {words}"
        self.system("informational", content=line)

    def says(self, words: str) -> None:
        self._messages.put_nowait(AssistantMessage(content=[TextBlock(words)], model="opus"))

    def is_now(self, state: str) -> None:
        self.system("session_state_changed", state=state)

    def finishes(self, *, by_itself: bool = False, **fields: Any) -> None:
        """The turn has its result; `by_itself` for one that no prompt had opened."""
        said = {
            "subtype": "success",
            "duration_ms": 1,
            "duration_api_ms": 1,
            "is_error": False,
            "num_turns": 1,
            "session_id": "s1",
            "origin": {"kind": "task-notification"} if by_itself else None,
            **fields,
        }
        self._messages.put_nowait(ResultMessage(**said))

    def ends(self, failure: Exception | None = None) -> None:
        """The process ends; one that was asked to quit raises nothing."""
        self._failure = failure
        self._messages.put_nowait(None)

    async def receive_messages(self) -> Any:
        while (message := await self._messages.get()) is not None:
            yield message
            self._messages.task_done()
        if self._failure is not None:
            raise self._failure

    async def heard(self) -> None:
        """Until the device is through with all that was said."""
        async with asyncio.timeout(5):
            await self._messages.join()


def newest(cli: Cli, request: Request) -> Request:
    """What Claude Code 2.1.358 answers."""
    if request["subtype"] == "cancel_async_message":
        waits = [words for words in cli.queued if cli.names[words] == request["message_uuid"]]
        for words in waits:
            cli.queued.remove(words)
            cli.recalled.append(words)
        return {"cancelled": bool(waits)}
    if request["subtype"] == "apply_flag_settings":
        cli.level = request["settings"]["effortLevel"]
        return {}
    assert request["subtype"] == "get_settings"
    # `max` has no place in a settings file, and is applied all the same.
    said = None if cli.level == "max" else cli.level
    return {"applied": {"effort": cli.level}, "effective": {"effortLevel": said}, "sources": []}


def knows_no_such_request(cli: Cli, request: Request) -> Request:
    raise Exception(f"Unsupported control request subtype: {request['subtype']}")


class Claudes:
    """Every CLI this computer started, and how it treats the next ones."""

    def __init__(self, *, eager: bool = False) -> None:
        # Whether they take what they are sent at once. Otherwise a test says when.
        self.eager = eager
        self.started: list[Cli] = []
        self.failures: list[Exception | None] = []
        self.answers: Answers = newest
        self.while_starting: Moment | None = None
        self.while_ending: Moment | None = None

    def __call__(self, options: Any) -> Cli:
        cli = Cli(self, options)
        self.started.append(cli)
        return cli

    @property
    def prompts(self) -> list[list[str]]:
        """What each of them was sent."""
        return [cli.prompts for cli in self.started]


class Bench:
    """One Claude session at `high`, its runner, and what the apps were told."""

    def __init__(self, tmp_path: Path, claudes: Claudes, *, steers: bool) -> None:
        claude = AgentInfo(agent="claude", available=True, efforts=list(plugin.EFFORTS))
        self.device = Device(tmp_path, [claude])
        self.hub = self.device.hub
        self.claudes = claudes
        self.entry = self.hub.register_mirrored(
            Session(
                session_id="s1",
                device_id="d1",
                agent="claude",
                cwd=str(tmp_path),
                control="remote",
                effort="high",
            )
        )

        async def on_turn_end() -> None:
            self.hub.schedule_drain(self.entry)

        self.runner = ClaudeRunner(
            self.entry.channel,
            binary="/bin/claude",
            cwd=str(tmp_path),
            effort="high",
            setting_sources=[],
            steers=steers,
            on_turn_end=on_turn_end,
        )
        self.entry.runner = self.runner

    @property
    def cli(self) -> Cli:
        """The one that runs now."""
        return self.claudes.started[-1]

    def said(self, *kinds: str) -> list[tuple[str, str]]:
        """The conversation in short: each event's kind, and its words or its reason."""
        rows = []
        for frame in self.device.frames:
            event = frame.get("event") or {}
            if event.get("kind") in kinds:
                words = event.get("text") or event.get("message") or event.get("stop_reason") or ""
                rows.append((event["kind"], words))
        return rows

    @property
    def conversation(self) -> list[tuple[str, str]]:
        return self.said("user_message", "notice", "error", "turn_started", "turn_completed")

    async def set_effort(self, level: str) -> None:
        await self.hub.set_options({"session_id": "s1", "effort": level})

    async def restart(self) -> None:
        self.runner._down = True
        await self.runner._reconnect()


@asynccontextmanager
async def running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, claudes: Claudes, *, steers: bool
) -> AsyncIterator[Bench]:
    monkeypatch.setattr(adapter, "ClaudeSDKClient", claudes)
    built = Bench(tmp_path, claudes, steers=steers)
    await built.runner.start()
    yield built
    await built.runner.close()
    built.device.registry.close()


@pytest.fixture(params=[False, True], ids=["older", "newer"])
async def bench(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Any:
    """A session with a Claude Code too old for messages during a turn, and one with a newer."""
    claudes = Claudes(eager=True)
    async with running(tmp_path, monkeypatch, claudes, steers=request.param) as built:
        yield built


class Gate:
    """Where the device is held up in the middle of something, until a test lets it go on."""

    def __init__(self) -> None:
        self.reached = asyncio.Event()
        self.opened = asyncio.Event()


def held_up(monkeypatch: pytest.MonkeyPatch, owner: Any, name: str) -> Gate:
    """Hold up the next call of a method, and no other."""
    gate, method = Gate(), getattr(owner, name)

    async def slowly(*args: Any, **kwargs: Any) -> Any:
        if not gate.reached.is_set():
            gate.reached.set()
            await gate.opened.wait()
        return await method(*args, **kwargs)

    monkeypatch.setattr(owner, name, slowly)
    return gate


async def until(met: Callable[[], bool]) -> None:
    """Let everything else go on until this is so."""
    async with asyncio.timeout(5):
        while not met():
            await asyncio.sleep(0)
