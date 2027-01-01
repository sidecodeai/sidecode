"""Wherever in a conversation the client is replaced, the apps are told the same (A86).

One conversation with something of everything is gone through by one client, and then over and over
with the client replaced after one of its steps, or while Codex goes on with the next ones. What the
apps have been told adds up to the same every time, and nothing in it is told twice.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest

from tests.codex_restart_helpers import (
    Client,
    CodexMachine,
    CodexThread,
    command,
    leave_to_run,
    message,
    subagent,
)
from tests.codex_restart_helpers import codex as codex
from tests.test_codex_daemon_sessions import CHILD, THREAD, child_row, settle

# What an app shows of the conversation in the end, from the top down.
BLOCKS = [
    ("user_message", "remote", "mend the tests"),
    ("assistant_text", "done", "I look at them."),
    ("tool_call", "failed", "pytest", "12 passed\n1 failed\n"),
    ("tool_call", "succeeded", "git commit", ""),
    ("approval", "resolved", "git commit", "allow"),
    ("user_message", "remote", "and the docs"),
    ("tool_call", "succeeded", "/root/review", ""),
    ("user_message", "queue", "then tag it"),
    ("assistant_text", "done", "I tag it."),
]
# What else it was told on the way.
REST = [
    ("meta", "on-request"),
    ("meta", "remote"),
    ("turn_started", "remote", 1),
    ("status", "running"),
    ("status", "needs_approval"),
    ("queue", "then tag it"),
    ("status", "running"),
    ("turn_completed", "completed", 1),
    ("status", "idle"),
    ("queue",),
    ("turn_started", "queue", 2),
    ("status", "running"),
    ("status", "running", "interrupting"),
    ("turn_completed", "interrupted", 2),
    ("status", "idle"),
]


@dataclass
class Talk:
    """One way through the conversation."""

    codex: CodexMachine
    client: Client

    @property
    def thread(self) -> CodexThread:
        return self.codex.thread

    async def goes_on(self, steps: Sequence[str]) -> None:
        for name in steps:
            await STEPS[name](self)
            await self._rest()

    async def _rest(self) -> None:
        """Wait until the client is done with all that Codex and the person have said so far."""
        await self.client.service.client.request("thread/loaded/list", {})
        await settle(self._is_at_rest)

    def _is_at_rest(self) -> bool:
        drainer = self.client.hub.entry(THREAD).drainer
        at_work = self.client.service.client._tasks
        return (drainer is None or drainer.done()) and len(at_work) <= len(self.thread.asking)

    async def allow(self) -> None:
        cards = [each for each in self.told() if each["kind"] == "approval"]
        await self.client.allow(cards[-1])
        await self.thread.hears()

    async def child_begins(self) -> None:
        self.thread.others[CHILD] = child_row()
        await self.thread.starts(subagent("agent-1", CHILD))
        await self.thread.finishes("agent-1")

    async def child_ends(self) -> None:
        self.thread.others[CHILD] = child_row(status={"type": "idle"})
        if self.codex.daemon.followed:
            idle = {"threadId": CHILD, "status": {"type": "idle"}}
            await self.codex.daemon.notify("thread/status/changed", idle)

    def told(self) -> list[dict[str, Any]]:
        """Every event of every client, in order."""
        frames = [frame for client in self.codex.clients for frame in client.frames]
        return [frame["event"] for frame in frames if frame.get("type") == "session.event"]


Step = Callable[[Talk], Awaitable[Any]]
# What takes a client: what the person does, and the message that waits for the turn's end.
CLIENT: dict[str, Step] = {
    "asks": lambda talk: talk.client.send("m-1", "mend the tests"),
    "queues": lambda talk: talk.client.send("m-2", "then tag it", mode="queue"),
    "allows": lambda talk: talk.allow(),
    "steers": lambda talk: talk.client.send("m-3", "and the docs"),
    "hands on": lambda talk: settle(lambda: len(talk.thread.turns) == 2),
    "stops": lambda talk: talk.client.hub.stop({"session_id": THREAD}),
}
# What Codex does, whether a client is there or not.
CODEX: dict[str, Step] = {
    "reads the prompt": lambda talk: talk.thread.reads("mend the tests"),
    "begins to speak": lambda talk: talk.thread.starts(message("text-1")),
    "says a part": lambda talk: talk.thread.writes("text-1", "I look "),
    "says the rest": lambda talk: talk.thread.writes("text-1", "at them."),
    "has spoken": lambda talk: talk.thread.finishes("text-1"),
    "runs the tests": lambda talk: talk.thread.starts(command("call-1", "pytest")),
    "prints a line": lambda talk: talk.thread.prints("call-1", "12 passed\n"),
    "begins a commit": lambda talk: talk.thread.starts(command("call-2", "git commit")),
    "asks for leave": lambda talk: talk.thread.asks(1, *leave_to_run("call-2", "git commit")),
    "prints another": lambda talk: talk.thread.prints("call-1", "1 failed\n"),
    "has run the tests": lambda talk: talk.thread.finishes("call-1", status="failed", exitCode=1),
    "has committed": lambda talk: talk.thread.finishes("call-2", status="completed", exitCode=0),
    "reads the steer": lambda talk: talk.thread.reads("and the docs"),
    "starts a subagent": lambda talk: talk.child_begins(),
    "is done itself": lambda talk: talk.thread.ends(),
    "has no subagent": lambda talk: talk.child_ends(),
    "reads the next": lambda talk: talk.thread.reads("then tag it"),
    "says one more": lambda talk: talk.thread.says("text-2", "I tag it."),
}
STEPS = CLIENT | CODEX
CONVERSATION = [
    *("asks", "reads the prompt", "begins to speak", "says a part", "says the rest"),
    *("has spoken", "runs the tests", "prints a line", "begins a commit", "asks for leave"),
    *("queues", "prints another", "has run the tests", "allows", "has committed", "steers"),
    *("reads the steer", "starts a subagent", "is done itself", "has no subagent", "hands on"),
    *("reads the next", "says one more", "stops"),
]


@dataclass
class Shown:
    """What an app makes of the events: the blocks by their ids, and the rest in its order."""

    blocks: dict[str, dict[str, Any]] = field(default_factory=dict)
    rest: list[tuple[Any, ...]] = field(default_factory=list)
    turns: list[str] = field(default_factory=list)

    def take(self, event: dict[str, Any]) -> None:
        block_id, kind = event.get("block_id"), event["kind"]
        if block_id is None:
            self.rest.append(self._said(kind, event))
            return
        before = self.blocks.get(block_id)
        if not event.get("done", True):
            event = event | {"text": (before or {}).get("text", "") + event["delta"]}
        assert before is None or kind != "user_message", "one message, two bubbles"
        assert before is None or _brief(before) != _brief(event), "told twice"
        self.blocks[block_id] = event

    def _said(self, kind: str, event: dict[str, Any]) -> tuple[Any, ...]:
        if kind == "turn_started":
            self.turns.append(event["turn_id"])
            return kind, event["trigger"], len(self.turns)
        if kind == "turn_completed":
            return kind, event["stop_reason"], self.turns.index(event["turn_id"]) + 1
        if kind == "queue":
            return kind, *(each["text"] for each in event["pending"])
        names = ("state", "detail", "control", "permission_mode", "message", "text")
        return kind, *(event[name] for name in names if name in event)


def _brief(block: dict[str, Any]) -> tuple[Any, ...]:
    kind = block["kind"]
    if kind == "user_message":
        return kind, block["source"], block["text"]
    if kind == "assistant_text":
        return kind, "done" if block["done"] else "under way", block["text"]
    if kind == "approval":
        decision = block.get("decision") or {}
        return kind, block["status"], block["title"], decision.get("option_id", "")
    return kind, block["status"], block["title"], block.get("output", "")


def check(talk: Talk) -> None:
    shown = Shown()
    for event in talk.told():
        shown.take(event)
    assert [_brief(block) for block in shown.blocks.values()] == BLOCKS
    assert shown.rest == REST
    session = talk.client.shown()
    assert (session["state"], session["turn"], session["queued"]) == ("idle", None, 0)
    assert session["subagents"]["working"] == 0


async def replaced(codex: CodexMachine, before: int, after: int) -> None:
    """Go through it with a client until `before`, and with another one from `after` on."""
    talk = Talk(codex, await codex.client())
    await talk.goes_on(CONVERSATION[:before])
    await talk.client.stop()
    for name in CONVERSATION[before:after]:
        await STEPS[name](talk)
    talk.client = await codex.client()
    await talk.client.caught_up()
    await talk.goes_on(CONVERSATION[after:])
    check(talk)


async def test_one_client_tells_it_so(codex: CodexMachine) -> None:
    talk = Talk(codex, await codex.client())
    await talk.goes_on(CONVERSATION)
    check(talk)


@pytest.mark.parametrize("last", CONVERSATION[:-1])
async def test_two_clients_tell_the_same(codex: CodexMachine, last: str) -> None:
    """The second one starts when this step is done."""
    step = CONVERSATION.index(last) + 1
    await replaced(codex, step, step)


@pytest.mark.parametrize("first", CODEX)
async def test_so_they_do_when_codex_goes_on_between_them(codex: CodexMachine, first: str) -> None:
    """It does this step alone, and all the others up to the next one that takes a client."""
    step = CONVERSATION.index(first)
    there = next(at for at in range(step, len(CONVERSATION)) if CONVERSATION[at] in CLIENT)
    await replaced(codex, step, there)
