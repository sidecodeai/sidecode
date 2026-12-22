"""What a Grok runner has on hand when its join is cut off with the tick that made it.

`test_grok_service.py` has the plain case: nothing yet, and the next tick joins the session again.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.grok import adapter as grok_adapter
from rc_client.agents.grok import cursor as grok_cursor
from rc_client.agents.grok.leader import LeaderClient
from rc_client.agents.grok.service import GrokLeaderService
from rc_client.sessions.hub import SessionEntry, SessionHub
from tests.process_helpers import promptly, until
from tests.test_grok_runner import Peer, Recorder
from tests.test_grok_service import (
    SESSION,
    SHOT,
    build,
    home,
    inject,
    leader_peer,
    notification,
    permission_request,
    register,
)

__all__ = ["home"]

ENDINGS = Path(__file__).parent / "fixtures" / "grok" / "question-endings.json"


@dataclass
class Joining:
    """A tick in the middle of a join: the leader has not answered its `session/load`."""

    hub: SessionHub
    recorder: Recorder
    service: GrokLeaderService
    binary: str
    peer: Peer
    tick: asyncio.Task[None]

    @property
    def entry(self) -> SessionEntry:
        return self.hub.entries[SESSION]

    async def give_up(self) -> None:
        self.tick.cancel()
        with pytest.raises(asyncio.CancelledError):
            await promptly(self.tick)

    async def next_tick(self) -> None:
        await promptly(self.service.tick(self.binary))


@pytest.fixture
async def joining(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Joining]:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    # The apps have what the leader replays on a load: what they are sent here is new.
    grok_cursor.write(hub.registry, SESSION, 999)
    loading = asyncio.Event()
    request = LeaderClient.request

    async def first_load_unanswered(
        client: LeaderClient, method: str, params: dict[str, Any], timeout: float | None = None
    ) -> dict[str, Any]:
        if method == "session/load" and not loading.is_set():
            loading.set()
            await asyncio.Event().wait()
        return await request(client, method, params, timeout)

    monkeypatch.setattr(LeaderClient, "request", first_load_unanswered)
    tick = asyncio.create_task(service.tick(binary))
    try:
        await promptly(loading.wait())
        yield Joining(hub, recorder, service, binary, peer, tick)
    finally:
        tick.cancel()
        await service.stop()


def spoken(kind: str, text: str) -> dict[str, Any]:
    """One row of a turn at the terminal, as the leader sends it to everyone in the session."""
    update = {"sessionUpdate": kind, "content": {"type": "text", "text": text}}
    row: dict[str, Any] = notification(SESSION, update, {"promptId": "p-1", "streamStartMs": 1})
    return row


def question_request() -> dict[str, Any]:
    asked = json.loads(ENDINGS.read_text(encoding="utf-8"))["answered"]["request"]
    return {"jsonrpc": "2.0", "id": 7002, "method": "_x.ai/ask_user_question", "params": asked}


@pytest.mark.parametrize("state", ["readonly", "running"])
async def test_a_session_the_mirror_had_as_the_terminals_is_joined_again(
    joining: Joining, state: Any
) -> None:
    """How the mirror left the session says nothing about whether the new runner is in use."""
    joining.entry.session.state = state

    await joining.give_up()
    await joining.next_tick()

    assert joining.entry.runner is not None
    assert len(joining.peer.calls("session/load")) == 1


async def test_a_runner_put_there_since_is_left_alone(joining: Joining) -> None:
    """The person closed the session during the join, and a message took it up again."""
    other = joining.service.runner_for(joining.entry, resume=SESSION)
    joining.entry.runner = other

    await joining.give_up()

    assert joining.entry.runner is other
    assert joining.service.knows(SESSION) is True


async def test_a_message_on_its_way_keeps_the_runner(
    joining: Joining, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another one would not know the message for the device's own, and would show it twice."""
    stored = asyncio.Event()

    async def store(session_id: str, uploads: Any) -> list[Any]:
        await stored.wait()
        return []

    monkeypatch.setattr(grok_adapter, "store", store)
    runner = joining.entry.runner
    message = {"id": "m-1", "session_id": SESSION, "text": "go on", "attachments": [SHOT]}
    sending = asyncio.create_task(joining.hub.send(message))
    await until(joining.entry.lock.locked)

    await joining.give_up()

    assert runner is not None and joining.entry.runner is runner
    stored.set()
    assert (await promptly(sending))["accepted"] == "sent"


async def test_a_turn_keeps_the_runner_and_all_of_its_text(joining: Joining) -> None:
    """Another one would publish the rest of a text as if it were the whole of it."""
    inject(joining.peer, "1.json", spoken("user_message_chunk", "Look into it"))
    inject(joining.peer, "2.json", spoken("agent_message_chunk", "The first half, "))
    await until(lambda: bool(joining.recorder.events("assistant_text")))

    await joining.give_up()
    await joining.next_tick()

    inject(joining.peer, "3.json", spoken("agent_message_chunk", "and the second."))
    ending = {"sessionUpdate": "turn_completed", "prompt_id": "p-1", "stop_reason": "end_turn"}
    inject(joining.peer, "4.json", notification(SESSION, ending))
    await until(lambda: bool(joining.recorder.events("turn_completed")))
    whole = joining.recorder.events("assistant_text")[-1]
    assert (whole["done"], whole["text"]) == (True, "The first half, and the second.")


@pytest.mark.parametrize(
    ("prompt", "state"),
    [(permission_request(), "needs_approval"), (question_request(), "needs_input")],
    ids=["approval", "question"],
)
async def test_an_open_prompt_keeps_the_runner(
    joining: Joining, prompt: dict[str, Any], state: str
) -> None:
    """The leader asks whoever joins again, so another one would show the prompt twice."""
    runner = joining.entry.runner
    inject(joining.peer, "1.json", prompt)
    await until(lambda: joining.entry.session.state == state)

    await joining.give_up()

    assert runner is not None and joining.entry.runner is runner
    assert joining.service.knows(SESSION) is True


async def test_a_runner_that_was_taken_back_shows_no_prompt(joining: Joining) -> None:
    """The leader may load the session after all, and ask: nobody could answer through it."""
    await joining.give_up()
    inject(joining.peer, "1.json", permission_request())
    title = {"upserted": [{"sessionId": SESSION, "title": "Later"}], "removed": []}
    after = {"jsonrpc": "2.0", "method": "_x.ai/sessions/changed", "params": title}
    inject(joining.peer, "2.json", after)
    await until(lambda: joining.entry.session.title == "Later")

    assert joining.recorder.events("approval") == []
    assert joining.peer.reply(7001) is None

    await joining.next_tick()
    assert len(joining.peer.calls("session/load")) == 1
    assert joining.service.knows(SESSION) is True
