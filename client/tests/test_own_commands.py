"""Amendment A82: `/status` and `/skills`, answered by the device for every agent."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from rc_client.agents import registry as agents
from rc_client.agents.codex import commands as codex_commands
from rc_client.errors import RcError
from rc_client.models import AgentAccount, AgentInfo, Choice, Command, Session
from rc_client.sessions import own_commands
from rc_client.sessions.hub import SessionEntry, SessionHub

from .test_hub import FakeRunner, add_session, build_hub

REQUEST = "5c1d7e2a-9b3f-4a8c-8d6e-0f1a2b3c4d5e"
SKILLS = [
    Command("compact", "Summarise the conversation", group="Built-in"),
    Command("deep-research", "Research a question", group="Workflows"),
    Command("release-notes", "Draft release notes", group="Skills", source="project"),
    Command("codex:review", "Run a Codex review", group="Plugins"),
    Command("tidy", "x" * 130, group="Skills"),
]


def info(**known: Any) -> AgentInfo:
    fields: dict[str, Any] = {
        "agent": "claude",
        "available": True,
        "version": "2.1.358",
        "path": "/bin/claude",
        "models": [Choice("opus", "Opus 5.6")],
        "permission_modes": [Choice("acceptEdits", "Auto-accept edits")],
        "capabilities": ["takeover", "commands"],
        "accounts": [AgentAccount("anthropic", "account", plan="max", email="me@example.com")],
    }
    return AgentInfo(**{**fields, **known})


class Bench:
    """A hub with one session, and what it published."""

    def __init__(self, tmp_path: Path) -> None:
        self.hub, self.frames, self.registry = build_hub(tmp_path)
        self.info = info()
        self.hub._agents = lambda: [self.info]
        self.entry = add_session(self.hub)

    async def run(self, name: str, **more: Any) -> dict[str, Any]:
        return await self.hub.command({"session_id": "sess-1", "name": name, "id": REQUEST, **more})

    def events(self) -> list[dict[str, Any]]:
        return [frame["event"] for frame in self.frames if frame.get("type") == "session.event"]

    def printed(self) -> str:
        return str(self.events()[-1]["output"])


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    built = Bench(tmp_path)
    yield built
    built.registry.close()


# ------------------------------------------------------------------ the list


def test_the_two_stand_with_the_built_in_ones() -> None:
    listed = own_commands.offered([SKILLS[2], SKILLS[0], SKILLS[1]])
    assert [command.name for command in listed] == [
        "compact",
        "status",
        "skills",
        "release-notes",
        "deep-research",
    ]
    assert listed[1].to_dict() == {
        "name": "status",
        "description": "Show the session's model, settings and context use",
        "group": "Built-in",
        "anytime": True,
    }
    # An agent that draws no distinction gets none.
    assert own_commands.offered([Command("goal", "Set a goal")])[1].group is None


def test_an_agent_s_own_command_of_the_name_is_the_one() -> None:
    mine = Command("status", "A skill called status", group="Skills")
    listed = own_commands.offered([mine])
    assert [(command.name, command.anytime) for command in listed] == [
        ("skills", True),
        ("status", False),
    ]
    assert own_commands.offered(codex_commands.listing()) == codex_commands.listing()


# ----------------------------------------------------------------- the words


def test_a_status_says_what_is_known_a_line_each() -> None:
    session = Session(
        session_id="sess-1",
        device_id="dev-1",
        agent="claude",
        cwd="/work/app",
        model="opus",
        effort="high",
        permission_mode="acceptEdits",
        git={"branch": "main"},
        usage={"context_used": 18_100, "context_window": 400_000},
    )
    assert own_commands.status_text(session, info(), "2.1.357").splitlines() == [
        "Model: Opus 5.6",
        "Effort: high",
        "Permission mode: Auto-accept edits",
        "Directory: /work/app",
        "Branch: main",
        "Context: 18,100 of 400,000 tokens (5%)",
        "Agent: Claude Code 2.1.357",
        "Plan: Max",
        "Session: sess-1",
    ]


def test_a_status_leaves_out_what_is_not_known_and_who_is_signed_in() -> None:
    session = Session(session_id="s", device_id="d", agent="grok", cwd="/r", speed="fast")
    grok = info(agent="grok", version=None, speeds=[Choice("fast", "Fast")], accounts=None)
    session.usage = {"context_used": 1200, "context_window": None}
    assert own_commands.status_text(session, grok).splitlines() == [
        "Speed: Fast",
        "Directory: /r",
        "Context: 1,200 tokens",
        "Agent: Grok Build",
        "Session: s",
    ]
    several = [AgentAccount("a", "account", plan="pro"), AgentAccount("b", "account", plan="max")]
    for accounts in (several, [AgentAccount("a", "api_key")], []):
        assert "Plan" not in own_commands.status_text(session, info(accounts=accounts))
    finer = [AgentAccount("a", "account", plan="max", tier="Max 5x", email="me@example.com")]
    told = own_commands.status_text(session, info(accounts=finer))
    assert "Plan: Max 5x" in told
    assert "@" not in told


def test_the_skills_are_counted_and_listed_with_where_they_come_from() -> None:
    assert own_commands.skills_text(SKILLS).splitlines() == [
        "3 skills",
        "  release-notes [project]: Draft release notes",
        "  codex:review [plugin]: Run a Codex review",
        f"  tidy: {'x' * 119}…",
    ]
    assert own_commands.skills_text(SKILLS[:2]) == "no skills are available here"


def test_an_agent_that_draws_no_line_has_them_in_one_list() -> None:
    many = [Command(f"c{number}", f"c{number}") for number in range(own_commands.MAX_ROWS + 3)]
    lines = own_commands.skills_text(many).splitlines()
    assert (lines[0], lines[1], lines[-1]) == ("203 skills and commands", "  c0", "  … and 3 more")
    assert own_commands.skills_text(many[:1]).splitlines()[0] == "1 skill or command"


# --------------------------------------------------------------- the running


async def test_a_status_is_an_echo_and_one_finished_block(bench: Bench) -> None:
    before = (bench.entry.session.control, bench.entry.session.state, bench.entry.session.held)
    assert await bench.run("/status") == {}

    echo, done = bench.events()
    assert (echo["kind"], echo["text"], echo["block_id"]) == ("user_message", "/status", REQUEST)
    # Never a running one before it: the session's line would say that the agent is at work.
    assert (done["kind"], done["status"]) == ("tool_call", "succeeded")
    assert (done["tool"], done["title"], done["tool_kind"]) == ("/status", "/status", "other")
    assert "Agent: Claude Code 2.1.358" in done["output"]
    assert "example.com" not in json.dumps(bench.frames)
    session = bench.entry.session
    assert (session.control, session.state, session.held) == before
    runner = bench.entry.runner
    assert isinstance(runner, FakeRunner) and runner.commands_run == []

    # The app that sends it again is answered and nothing is said twice.
    assert await bench.run("/status") == {}
    assert len(bench.events()) == 2


async def test_it_runs_beside_a_turn_and_whatever_else_is_asked(bench: Bench) -> None:
    await bench.hub.send({"session_id": "sess-1", "text": "go", "mode": "auto"})
    assert bench.entry.runner is not None and bench.entry.runner.busy

    async with bench.entry.gate, bench.entry.lock:
        await asyncio.wait_for(bench.run("skills"), timeout=2)

    assert bench.printed() == "no skills are available here"
    assert bench.entry.session.turn is not None


@pytest.mark.parametrize("control", ["terminal", "none"])
async def test_it_starts_and_resumes_nothing(
    bench: Bench, control: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def resumed(self: SessionHub, entry: SessionEntry) -> None:
        raise AssertionError("a report resumed the session")

    async def listed(spec: agents.CommandsSpec) -> list[Command]:
        return SKILLS

    monkeypatch.setattr(SessionHub, "_resume", resumed)
    monkeypatch.setattr(agents.plugin("claude"), "commands", listed)
    bench.entry.runner = None
    bench.entry.session.control = control

    await bench.run("status")
    assert "Session: sess-1" in bench.printed()
    bench.frames.clear()
    await bench.hub.command({"session_id": "sess-1", "name": "skills"})
    assert bench.printed().startswith("3 skills\n")
    assert bench.entry.session.control == control


async def test_words_behind_it_are_refused(bench: Bench) -> None:
    with pytest.raises(RcError) as caught:
        await bench.run("status", argument="now")
    assert caught.value.code == "bad_request"
    assert bench.events() == []


async def test_a_report_of_the_agent_s_own_runs_during_a_turn(bench: Bench) -> None:
    """Codex answers `/usage` from its app-server, which no turn keeps from it."""
    runner = bench.entry.runner
    assert isinstance(runner, FakeRunner)

    async def listing() -> list[Command]:
        return codex_commands.listing()

    runner.commands = listing  # type: ignore[method-assign]
    ran: list[str] = []

    async def command(name: str, argument: str | None, block_id: str) -> None:
        ran.append(name)

    runner.command = command  # type: ignore[method-assign]
    await bench.hub.send({"session_id": "sess-1", "text": "go", "mode": "auto"})

    await bench.run("usage")
    with pytest.raises(RcError) as caught:
        await bench.hub.command({"session_id": "sess-1", "name": "review"})

    assert (ran, caught.value.code) == (["usage"], "conflict")


@pytest.mark.parametrize("ready", [True, False])
async def test_codex_skills_come_from_its_daemon_with_no_session_open(ready: bool) -> None:
    asked: list[Any] = []

    async def request(method: str, params: dict[str, Any]) -> dict[str, Any]:
        asked.append((method, params))
        return {"data": [{"skills": [{"name": "deploy", "description": "Ship it"}]}]}

    daemon: Any = SimpleNamespace(ready=ready, client=SimpleNamespace(request=request))
    session = Session(session_id="t", device_id="d", agent="codex", cwd="/repo")
    told = await agents.offline_skills("codex", agents.CommandsSpec(session, codex_daemon=daemon))

    assert told is not None
    assert ("deploy" in told) is ready
    assert asked == ([("skills/list", {"cwds": ["/repo"]})] if ready else [])
    assert await agents.offline_skills("claude", agents.CommandsSpec(session)) is None


async def test_a_report_that_fails_does_not_run_on(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def failing(agent: str, spec: Any) -> str:
        raise RcError("timeout", "the agent took too long")

    async def listed(spec: agents.CommandsSpec) -> list[Command]:
        return SKILLS

    monkeypatch.setattr("rc_client.sessions.hub.offline_skills", failing)
    monkeypatch.setattr(agents.plugin("claude"), "commands", listed)
    bench.entry.runner = None
    with pytest.raises(RcError):
        await bench.run("skills")

    last = bench.events()[-1]
    assert (last["status"], last["output"]) == ("failed", "the agent took too long")
