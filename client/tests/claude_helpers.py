"""Stand-ins for Claude Code as the SDK runs it, and one session that uses them."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import CLIConnectionError, ResultMessage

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
        return self.cli.device.answers(self.cli, request)


class Cli:
    """Stands in for `ClaudeSDKClient` and the CLI it started at one level."""

    def __init__(self, device: Claudes, level: str | None) -> None:
        self.device = device
        self.level = level
        self.prompts: list[str] = []
        self.broken = False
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

    async def query(self, prompt: str) -> None:
        if self._query is None or self.broken:
            raise CLIConnectionError("Not connected. Call connect() first.")
        self.prompts.append(prompt)

    async def interrupt(self) -> None:
        """Heard, and nothing more: a test says when the turn ends."""

    async def get_server_info(self) -> dict[str, Any]:
        if self._query is None:
            raise CLIConnectionError("Not connected. Call connect() first.")
        return {"commands": [{"name": "compact", "description": "", "argumentHint": ""}]}

    def finishes(self) -> None:
        """The turn ends by itself."""
        self._messages.put_nowait(
            ResultMessage(
                subtype="success",
                duration_ms=1,
                duration_api_ms=1,
                is_error=False,
                num_turns=1,
                session_id="s1",
            )
        )

    def ends(self, failure: Exception | None = None) -> None:
        """The process ends; one that was asked to quit raises nothing."""
        self._failure = failure
        self._messages.put_nowait(None)

    async def receive_messages(self) -> Any:
        while (message := await self._messages.get()) is not None:
            yield message
        if self._failure is not None:
            raise self._failure


def newest(cli: Cli, request: Request) -> Request:
    """What Claude Code 2.1.358 answers."""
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

    def __init__(self) -> None:
        self.started: list[Cli] = []
        self.failures: list[Exception | None] = []
        self.answers: Answers = newest
        self.while_starting: Moment | None = None
        self.while_ending: Moment | None = None

    def __call__(self, options: Any) -> Cli:
        cli = Cli(self, options.effort)
        self.started.append(cli)
        return cli

    @property
    def prompts(self) -> list[list[str]]:
        """What each of them was sent."""
        return [cli.prompts for cli in self.started]


class Bench:
    """One Claude session at `high`, its runner, and what the apps were told."""

    def __init__(self, tmp_path: Path, claudes: Claudes) -> None:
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
            on_turn_end=on_turn_end,
        )
        self.entry.runner = self.runner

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


@pytest.fixture
async def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    claudes = Claudes()
    monkeypatch.setattr(adapter, "ClaudeSDKClient", claudes)
    built = Bench(tmp_path, claudes)
    await built.runner.start()
    yield built
    await built.runner.close()
    built.device.registry.close()


async def until(met: Callable[[], bool]) -> None:
    """Let everything else go on until this is so."""
    async with asyncio.timeout(5):
        while not met():
            await asyncio.sleep(0)
