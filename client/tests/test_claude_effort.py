"""A new effort level for a Claude that runs, and a Claude that has to be started again.

The CLI takes a level while it runs, so a restart is left for one that does not. On 2026-12-31 a
restart for a new level took longer than a busy computer was given, and the message it was made for
was gone without a word.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import CLIConnectionError

from rc_client import attachments
from rc_client.agents.base import UNDELIVERED
from rc_client.agents.claude import adapter, effort, plugin
from rc_client.agents.claude.adapter import ClaudeRunner
from rc_client.errors import RcError
from rc_client.models import AgentInfo, Session
from tests.past_helpers import Device

SHOT = {"name": "shot.png", "mime": "image/png", "data_base64": "aGVsbG8="}
RESTARTING = "restarting Claude to apply the new effort level"
AGAIN = "starting Claude again"


def too_slow() -> Exception:
    """What the SDK raises when the CLI does not answer in time."""
    failure = Exception("Control request timeout: initialize")
    failure.__cause__ = TimeoutError()
    return failure


class Query:
    """The SDK's private query object, as far as a control request goes."""

    def __init__(self, cli: Cli) -> None:
        self.cli = cli

    async def _send_control_request(
        self, request: dict[str, Any], timeout: float = 60.0
    ) -> dict[str, Any]:
        return self.cli.asked(request)


class Cli:
    """Stands in for `ClaudeSDKClient` and the CLI it started at one level."""

    def __init__(self, device: Claudes, level: str | None) -> None:
        self.device = device
        self.level = level
        self.prompts: list[str] = []
        self.broken = False
        self._query: Query | None = None

    async def connect(self) -> None:
        failure = self.device.failures.pop(0) if self.device.failures else None
        if failure is not None:
            raise failure
        if self.device.while_starting is not None:
            await self.device.while_starting()
        self._query = Query(self)

    async def disconnect(self) -> None:
        self._query = None

    def asked(self, request: dict[str, Any]) -> dict[str, Any]:
        if self.device.answers is not None:
            return self.device.answers(self, request)
        return newest(self, request)

    async def query(self, prompt: str) -> None:
        if self._query is None or self.broken:
            raise CLIConnectionError("Not connected. Call connect() first.")
        self.prompts.append(prompt)

    async def get_server_info(self) -> dict[str, Any]:
        if self._query is None:
            raise CLIConnectionError("Not connected. Call connect() first.")
        return {"commands": [{"name": "compact", "description": "", "argumentHint": ""}]}

    async def receive_messages(self) -> Any:
        return
        yield


Answers = Callable[[Cli, dict[str, Any]], dict[str, Any]]


class Claudes:
    """Every CLI this computer started, and how the next starts end."""

    def __init__(self) -> None:
        self.started: list[Cli] = []
        self.failures: list[Exception | None] = []
        self.answers: Answers | None = None
        self.while_starting: Callable[[], Any] | None = None

    def __call__(self, options: Any) -> Cli:
        cli = Cli(self, options.effort)
        self.started.append(cli)
        return cli


def newest(cli: Cli, request: dict[str, Any]) -> dict[str, Any]:
    """What Claude Code 2.1.358 answers."""
    if request["subtype"] == "apply_flag_settings":
        cli.level = request["settings"]["effortLevel"]
        return {}
    assert request["subtype"] == "get_settings"
    # `max` has no place in a settings file, and is applied all the same.
    said = None if cli.level == "max" else cli.level
    return {"applied": {"effort": cli.level}, "effective": {"effortLevel": said}, "sources": []}


def knows_no_such_request(cli: Cli, request: dict[str, Any]) -> dict[str, Any]:
    raise Exception(f"Unsupported control request subtype: {request['subtype']}")


def takes_it_and_does_not_know_it(cli: Cli, request: dict[str, Any]) -> dict[str, Any]:
    if request["subtype"] == "apply_flag_settings":
        return {}
    return {"effective": {}, "sources": []}


def stays_at_its_level(cli: Cli, request: dict[str, Any]) -> dict[str, Any]:
    """The person's environment sets one, which outranks what anybody asks."""
    if request["subtype"] == "apply_flag_settings":
        return {}
    return {"applied": {"effort": "high"}, "effective": {"effortLevel": "low"}, "sources": []}


def has_no_levels(cli: Cli, request: dict[str, Any]) -> dict[str, Any]:
    """A model without them: the setting is kept for the next model."""
    if request["subtype"] == "apply_flag_settings":
        return {}
    return {"applied": {"effort": None}, "effective": {"effortLevel": "low"}, "sources": []}


class Bench:
    """One Claude session at `high`, its runner, and what the apps were told."""

    def __init__(self, tmp_path: Path, claudes: Claudes) -> None:
        claude = AgentInfo(agent="claude", available=True, efforts=list(plugin.EFFORTS))
        self.device = Device(tmp_path, [claude])
        self.claudes = claudes
        self.entry = self.device.hub.register_mirrored(
            Session(
                session_id="s1",
                device_id="d1",
                agent="claude",
                cwd=str(tmp_path),
                control="remote",
                effort="high",
            )
        )
        self.runner = ClaudeRunner(
            self.entry.channel,
            binary="/bin/claude",
            cwd=str(tmp_path),
            effort="high",
            setting_sources=[],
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
        await self.device.hub.set_options({"session_id": "s1", "effort": level})


@pytest.fixture
async def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    claudes = Claudes()
    monkeypatch.setattr(adapter, "ClaudeSDKClient", claudes)
    built = Bench(tmp_path, claudes)
    await built.runner.start()
    yield built
    await built.runner.close()
    built.device.registry.close()


# ---------------------------------------------------------------- while it runs


@pytest.mark.parametrize("level", ["low", "xhigh", "max"])
async def test_a_running_claude_takes_a_new_level(bench: Bench, level: str) -> None:
    await bench.set_effort(level)
    [cli] = bench.claudes.started
    assert cli.level == level

    await bench.runner.send("go", block_id="r1")

    assert (len(bench.claudes.started), cli.prompts) == (1, ["go"])
    assert bench.conversation == [("user_message", "go"), ("turn_started", "")]


async def test_a_model_without_levels_is_no_reason_for_a_restart(bench: Bench) -> None:
    bench.claudes.answers = has_no_levels
    await bench.set_effort("low")
    await bench.runner.send("go", block_id="r1")
    assert [cli.prompts for cli in bench.claudes.started] == [["go"]]


@pytest.mark.parametrize(
    "answers", [knows_no_such_request, takes_it_and_does_not_know_it, stays_at_its_level]
)
async def test_one_that_does_not_take_it_is_restarted_for_the_next_message(
    bench: Bench, answers: Answers
) -> None:
    bench.claudes.answers = answers
    await bench.set_effort("low")
    assert len(bench.claudes.started) == 1, "nothing is stopped before there is a message"

    await bench.runner.send("go", block_id="r1")
    await bench.runner.send("on", block_id="r2")

    assert [(cli.level, cli.prompts) for cli in bench.claudes.started] == [
        ("high", []),
        ("low", ["go", "on"]),
    ]
    assert bench.said("user_message", "notice")[:2] == [
        ("user_message", "go"),
        ("notice", RESTARTING),
    ]


async def test_a_level_it_missed_is_offered_again_before_a_restart(bench: Bench) -> None:
    """A computer too busy to answer once may answer when the message comes."""
    bench.claudes.answers = knows_no_such_request
    await bench.set_effort("low")
    bench.claudes.answers = None

    await bench.runner.send("go", block_id="r1")

    assert [(cli.level, cli.prompts) for cli in bench.claudes.started] == [("low", ["go"])]


async def test_a_level_chosen_while_claude_starts_is_not_lost(bench: Bench) -> None:
    async def meanwhile() -> None:
        bench.claudes.while_starting = None
        await bench.set_effort("low")

    bench.claudes.while_starting = meanwhile
    await bench.runner._reconnect()
    assert bench.claudes.started[-1].level == "high"

    await bench.runner.send("go", block_id="r1")

    assert bench.claudes.started[-1].level == "low"
    assert len(bench.claudes.started) == 2


async def test_a_client_without_the_private_request_takes_none() -> None:
    assert not await effort.change(object(), "low")
    assert not await effort.change(None, "low")


# --------------------------------------------------------- when it does not come up


async def test_a_restart_that_is_too_slow_says_so_below_the_message(bench: Bench) -> None:
    bench.claudes.answers = knows_no_such_request
    await bench.set_effort("low")
    bench.claudes.failures = [too_slow()]

    with pytest.raises(RcError) as refused:
        await bench.runner.send("go", [SHOT], block_id="r1")

    assert (refused.value.code, refused.value.message) == ("agent_unavailable", adapter.TOO_SLOW)
    assert bench.conversation == [
        ("user_message", "go"),
        ("notice", RESTARTING),
        ("notice", UNDELIVERED),
    ]
    assert not bench.runner.busy
    folder = attachments.state_root() / "s1"
    assert not folder.is_dir() or not list(folder.rglob("*.png"))

    await bench.runner.send("go", block_id="r2")
    assert (bench.claudes.started[-1].level, bench.claudes.started[-1].prompts) == ("low", ["go"])
    assert bench.conversation[3:] == [
        ("user_message", "go"),
        ("notice", AGAIN),
        ("turn_started", ""),
    ]


async def test_a_restart_that_fails_otherwise_gives_its_reason(bench: Bench) -> None:
    bench.claudes.answers = knows_no_such_request
    await bench.set_effort("low")
    bench.claudes.failures = [RuntimeError("no such session")]

    with pytest.raises(RcError, match="no such session") as refused:
        await bench.runner.send("go", block_id="r1")

    assert refused.value.code == "agent_unavailable"
    assert bench.conversation[-1] == ("notice", UNDELIVERED)


async def test_a_queued_message_that_is_not_delivered_says_so_too(bench: Bench) -> None:
    """Nobody waits for an answer when the queue sends, so the reason stands there as well."""
    bench.claudes.answers = knows_no_such_request
    await bench.set_effort("low")
    bench.claudes.failures = [too_slow()]
    bench.entry.queue.append(
        {"id": "q1", "text": "later", "attachments": [], "source": "remote", "ts": 1}
    )

    async with bench.entry.lock:
        await bench.device.hub._drain_once(bench.entry)

    assert bench.conversation == [
        ("user_message", "later"),
        ("notice", RESTARTING),
        ("notice", UNDELIVERED),
        ("error", adapter.TOO_SLOW),
    ]
    assert not bench.runner.busy


async def test_a_claude_that_is_gone_is_started_again_by_the_message_after(bench: Bench) -> None:
    [cli] = bench.claudes.started
    cli.broken = True

    with pytest.raises(RcError):
        await bench.runner.send("go", block_id="r1")

    assert bench.conversation == [
        ("user_message", "go"),
        ("turn_started", ""),
        ("turn_completed", "error"),
        ("notice", UNDELIVERED),
    ]
    await bench.runner.send("again", block_id="r2")
    assert [other.prompts for other in bench.claudes.started] == [[], ["again"]]


async def test_a_command_starts_a_claude_that_did_not_come_up(bench: Bench) -> None:
    bench.claudes.failures = [too_slow()]
    with pytest.raises(RcError):
        await bench.runner._reconnect()
    assert [command.name for command in await bench.runner.commands()] == ["compact"]

    await bench.runner.command("compact", None, "r1")

    assert bench.claudes.started[-1].prompts == ["/compact"]


async def test_a_stop_ends_the_turn_even_when_claude_does_not_come_back(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter, "DRAIN_TIMEOUT", 0.01)
    await bench.runner.send("go", block_id="r1")
    bench.claudes.failures = [too_slow()]

    with pytest.raises(RcError, match="did not start in time"):
        await bench.runner.interrupt()

    assert not bench.runner.busy
    assert bench.said("turn_completed") == [("turn_completed", "interrupted")]


# ---------------------------------------------------------------- how long it may take


async def test_claude_has_two_minutes_to_start(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(adapter.START_TIMEOUT_ENV)
    await bench.runner._reconnect()
    assert os.environ[adapter.START_TIMEOUT_ENV] == "120000"

    monkeypatch.setenv(adapter.START_TIMEOUT_ENV, "300000")
    await bench.runner._reconnect()
    assert os.environ[adapter.START_TIMEOUT_ENV] == "300000", "the person's own limit stays"
