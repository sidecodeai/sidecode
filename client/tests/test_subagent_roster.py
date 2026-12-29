"""The list of a session's subagents, as each agent program tells of them (A76)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude.roster import ClaudeRoster
from rc_client.agents.codex.daemon.roster import CodexRoster
from rc_client.agents.grok.translate import GrokTranslator
from rc_client.agents.roster import MAX_ITEMS, MAX_TASK, Subagent, summary_of
from tests.test_hub import add_session, build_hub

STARTED = "2026-12-29T06:00:00.000Z"
STARTED_MS = 1798524000000


def row(kind: str, **message: Any) -> dict[str, Any]:
    return {"type": kind, "timestamp": STARTED, "message": {"role": kind, **message}}


ASKED = row("user", content="Look at the tests")
ENDED = row("assistant", content=[], stop_reason="end_turn")
REFUSED = {**ENDED, "isApiErrorMessage": True}
STOPPED = row("user", content=[{"type": "text", "text": "[Request interrupted by user]"}])


class Home:
    """A Claude Code folder with one session in it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.transcript = root / "projects" / "shop" / "s1.jsonl"
        self.agents = root / "projects" / "shop" / "s1" / "subagents"
        self.agents.mkdir(parents=True)

    def agent(self, ident: str, *rows: dict[str, Any], age: float = 0, **meta: Any) -> None:
        path = self.agents / f"agent-{ident}.jsonl"
        path.write_text("".join(json.dumps(item) + "\n" for item in (ASKED, *rows)))
        described = {"agentType": "Explore", "description": "Read the tests", **meta}
        path.with_suffix(".meta.json").write_text(json.dumps(described))
        os.utime(path, (time.time() - age, time.time() - age))

    def team(self, *names: str) -> None:
        config = self.root / "teams" / "shop-team" / "config.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({"members": [{"name": name} for name in names]}))

    def states(self) -> dict[str, str]:
        return {
            agent.id: agent.state for agent in ClaudeRoster.for_transcript(self.transcript).read()
        }


def test_claude_says_who_each_is_and_how_it_is_doing(tmp_path: Path) -> None:
    home = Home(tmp_path)
    home.agent("a")
    home.agent("b", ENDED)
    home.agent("c", REFUSED)
    home.agent("d", STOPPED)
    home.agent("e", age=3600)
    assert home.states() == {
        "a": "working",
        "b": "done",
        "c": "failed",
        "d": "stopped",
        "e": "stopped",
    }
    agent = next(a for a in ClaudeRoster.for_transcript(home.transcript).read() if a.id == "a")
    assert (agent.name, agent.task) == ("Explore", "Read the tests")
    assert agent.started_at == STARTED_MS


def test_a_claude_teammate_waits_while_its_team_lists_it(tmp_path: Path) -> None:
    home = Home(tmp_path)
    mate: dict[str, Any] = {"taskKind": "in_process_teammate", "teamName": "shop-team"}
    home.agent("a", ENDED, name="tests", **mate)
    home.agent("b", ENDED, name="docs", **mate)
    home.agent("c", name="build", **mate)
    home.team("tests", "build")
    assert home.states() == {"a": "idle", "b": "done", "c": "working"}


def test_a_claude_subagent_that_goes_on_is_read_again(tmp_path: Path) -> None:
    home = Home(tmp_path)
    home.agent("a", ENDED)
    reader = ClaudeRoster.for_transcript(home.transcript)
    assert [agent.state for agent in reader.read()] == ["done"]
    home.agent("a", ENDED, ASKED)
    assert [agent.state for agent in reader.read()] == ["working"]


CHILD = "019ae000-0000-7000-8000-000000000001"


def test_codex_names_its_subagents_and_says_how_each_ended() -> None:
    roster = CodexRoster()
    spawn = {
        "type": "collabAgentToolCall",
        "tool": "spawnAgent",
        "prompt": "Review the payment code",
        "receiverThreadIds": [CHILD],
        "agentsStates": {CHILD: {"status": "running"}},
    }
    roster.item(spawn, True)
    source = {"subAgent": {"thread_spawn": {"agent_nickname": "Atlas", "agent_role": "reviewer"}}}
    roster.introduce(CHILD, {"id": CHILD, "source": source, "preview": "ignored"})
    told = roster.summary()
    assert told is not None and told["working"] == 1
    item = told["items"][0]
    assert (item["name"], item["task"], item["state"]) == (
        "Atlas",
        "Review the payment code",
        "working",
    )
    assert item["ended_at"] is None and item["started_at"] is not None
    for word, state in {"completed": "done", "errored": "failed", "shutdown": "stopped"}.items():
        roster.activity(CHILD, True)
        roster.item({**spawn, "tool": "wait", "agentsStates": {CHILD: {"status": word}}}, True)
        told = roster.summary()
        assert told is not None and told["working"] == 0
        assert told["items"][0]["state"] == state


def codex_row(kind: str) -> dict[str, Any]:
    """The row Codex 0.180.0 writes for a real subagent."""
    row = {"type": "subAgentActivity", "kind": kind, "agentThreadId": CHILD}
    return {**row, "agentPath": "/root/check_tests"}


def test_codex_calls_a_subagent_by_its_path_and_a_started_one_works_on() -> None:
    roster = CodexRoster()
    # Codex completes the row at once; the subagent has only begun.
    for completed in (False, True):
        roster.item(codex_row("started"), completed)
    told = roster.summary()
    assert told is not None and told["working"] == 1
    assert told["items"][0]["name"] == "check_tests"
    source = {"subAgent": {"thread_spawn": {"agent_nickname": "Halley"}}}
    roster.introduce(CHILD, {"id": CHILD, "source": source, "preview": ""})
    roster.item(codex_row("completed"), True)
    # Its agent then closes it, which Codex calls an interruption.
    roster.item(codex_row("interrupted"), True)
    item = (roster.summary() or {})["items"][0]
    assert (item["name"], item["state"]) == ("check_tests", "done")


def test_a_codex_subagent_cut_short_has_stopped() -> None:
    roster = CodexRoster()
    roster.item(codex_row("started"), True)
    roster.item(codex_row("interrupted"), True)
    assert (roster.summary() or {})["items"][0]["state"] == "stopped"


def test_a_codex_subagent_let_go_has_stopped() -> None:
    roster = CodexRoster()
    roster.activity(CHILD, True)
    roster.let_go(frozenset({CHILD}))
    assert (roster.summary() or {})["working"] == 1
    roster.let_go(frozenset())
    assert (roster.summary() or {})["items"][0]["state"] == "stopped"


def test_the_list_is_bounded_and_those_at_work_come_first() -> None:
    ended = [Subagent(f"d{n}", "", "", "done", n, n) for n in range(MAX_ITEMS)]
    working = [Subagent(f"w{n}", "", "x" * 400, "working", 10 - n, 5) for n in range(3)]
    told = summary_of([*ended, *working])
    assert told is not None and told["working"] == 3
    assert [item["id"] for item in told["items"][:5]] == ["w2", "w1", "w0", "d23", "d22"]
    assert len(told["items"]) == MAX_ITEMS
    assert len(told["items"][0]["task"]) == MAX_TASK and told["items"][0]["ended_at"] is None
    assert summary_of([]) is None


def grok(translator: GrokTranslator, kind: str, **update: Any) -> dict[str, Any]:
    params = {"sessionId": "s1", "update": {"sessionUpdate": kind, "subagent_id": "g1", **update}}
    (emit,) = translator.notification("_x.ai/session_notification", params)
    assert emit.kind == "subagents"
    told: dict[str, Any] = emit.fields["subagents"]
    return told


def test_grok_says_when_each_begins_and_ends() -> None:
    translator = GrokTranslator()
    told = grok(translator, "subagent_spawned", subagent_type="explore", description="Find callers")
    assert told["working"] == 1
    item = told["items"][0]
    assert (item["name"], item["task"], item["state"]) == ("explore", "Find callers", "working")
    assert grok(translator, "subagent_progress", turn_count=2)["working"] == 1
    ended = grok(translator, "subagent_finished", status="completed", output="ready", turns=1)
    assert ended["items"][0]["state"] == "done"
    # Word of progress that arrives late wakes nobody.
    assert grok(translator, "subagent_progress")["working"] == 0
    assert grok(translator, "subagent_spawned")["working"] == 1
    assert grok(translator, "subagent_finished", error="x")["items"][0]["state"] == "failed"
    grok(translator, "subagent_spawned")
    ended = grok(translator, "subagent_finished", status="cancelled")
    assert ended["items"][0]["state"] == "stopped"


@pytest.mark.asyncio
async def test_a_session_nobody_runs_has_nobody_at_work(tmp_path: Path) -> None:
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    told = summary_of([Subagent("a", "", "", "working", 1), Subagent("b", "", "", "idle", 1, 2)])
    before = entry.session.updated_at
    await entry.channel.publish_subagents(told)
    assert entry.session.to_dict()["subagents"] == told
    assert entry.session.updated_at == before
    assert "subagents" not in entry.session.record()
    entry.session.control = "none"
    await entry.channel.publish_summary()
    over = entry.session.subagents
    assert over is not None and over["working"] == 0
    assert {item["id"]: item["state"] for item in over["items"]} == {"a": "stopped", "b": "done"}
    registry.close()
