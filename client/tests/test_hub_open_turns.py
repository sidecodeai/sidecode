"""What the hub sends to an agent that is idle itself while its turn stays open (amendment A84).

Claude Code hands work to subagents and waits for them with nothing to do. The hub asks the runner
whether its agent is idle (`agent_idle`), and a small fake answers here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from rc_client.errors import RcError
from rc_client.sessions.channel import SessionChannel
from rc_client.sessions.hub import SessionEntry, SessionHub
from tests.helpers import drain
from tests.test_hub import FakeRunner, add_session
from tests.test_hub_commands import commanding_hub


class HandingRunner(FakeRunner):
    """An agent that hands its work on: idle itself, in a turn that stays open for that."""

    def __init__(self, channel: SessionChannel, *, steer: bool = True) -> None:
        super().__init__(channel, steer=steer)
        self.agent_idle = True
        self.goes_on = False  # with messages it had not read, once it is stopped

    async def send(
        self,
        text: str,
        attachments: list[dict[str, Any]] | None = None,
        source: str = "remote",
        block_id: str | None = None,
    ) -> None:
        self.agent_idle = False
        await super().send(text, attachments, source, block_id)

    async def interrupt(self) -> bool:
        await super().interrupt()
        self._busy = self.goes_on
        self.agent_idle = not self.goes_on
        return True


class Driven:
    """A session whose agent works on the message `first`."""

    def __init__(self, tmp_path: Path) -> None:
        self.hub: SessionHub
        self.hub, self.frames = commanding_hub(tmp_path)
        self.entry: SessionEntry = add_session(self.hub)
        self.runner = HandingRunner(self.entry.channel)
        self.entry.runner = self.runner

    async def send(self, text: str, mode: str = "auto", source: str = "remote") -> dict[str, Any]:
        params = {"session_id": "sess-1", "id": f"id of {text}", "text": text, "mode": mode}
        return await self.hub.send(params, source)

    async def hand_on(self) -> None:
        """The agent has done its own part, which a runner reports as it does a turn's end."""
        self.runner.agent_idle = True
        await drain(self.hub, self.entry)

    def waiting(self) -> list[str]:
        return [str(item["text"]) for item in self.entry.queue]


@pytest.fixture
async def driven(tmp_path: Path) -> Any:
    built = Driven(tmp_path)
    await built.send("first")
    yield built
    built.hub.registry.close()


async def test_a_message_goes_into_a_turn_that_is_only_held_open(driven: Driven) -> None:
    await driven.hand_on()
    assert driven.runner.busy
    assert await driven.send("second") == {"accepted": "sent"}
    assert driven.runner.sent == ["first", "second"]
    assert driven.runner.steered == []


async def test_the_queue_goes_on_inside_a_turn_that_is_only_held_open(driven: Driven) -> None:
    assert (await driven.send("second", "queue"))["accepted"] == "queued"
    assert (await driven.send("third", "queue"))["accepted"] == "queued"
    await driven.hand_on()
    assert (driven.runner.sent, driven.waiting()) == (["first", "second"], ["third"])
    await driven.hand_on()
    assert (driven.runner.sent[2:], driven.waiting()) == (["third"], [])
    assert driven.runner.sources == ["remote", "queue", "queue"]


async def test_a_message_to_be_queued_goes_out_at_once_in_such_a_turn(driven: Driven) -> None:
    await driven.hand_on()
    assert (await driven.send("second", "queue"))["accepted"] == "queued"
    assert (driven.runner.sent, driven.waiting()) == (["first", "second"], [])


async def test_a_command_runs_in_such_a_turn_and_not_while_the_agent_works(driven: Driven) -> None:
    params = {"session_id": "sess-1", "name": "compact"}
    with pytest.raises(RcError) as caught:
        await driven.hub.command(params)
    assert caught.value.code == "conflict"
    await driven.hand_on()
    assert await driven.hub.command(params) == {}
    assert [name for name, _, _ in driven.runner.commands_run] == ["compact"]


# ------------------------------------------------------------------- interrupt


async def test_an_interrupt_stops_a_turn_that_is_only_held_open(driven: Driven) -> None:
    await driven.hand_on()
    assert await driven.send("instead", "interrupt") == {"accepted": "sent"}
    assert (driven.runner.interrupts, driven.runner.sent) == (1, ["first", "instead"])


async def test_an_interrupt_joins_what_the_agent_goes_on_with(driven: Driven) -> None:
    """Claude Code takes the messages it had not read as its next turn (6.3, A84)."""
    driven.runner.goes_on = True
    assert await driven.send("instead", "interrupt") == {"accepted": "steered"}
    assert (driven.runner.sent, driven.runner.steered) == (["first"], ["instead"])


async def test_an_interrupt_the_agent_cannot_take_yet_is_the_next_to_go(driven: Driven) -> None:
    driven.runner.goes_on, driven.runner._steer = True, False
    await driven.send("later", "queue")
    waits = await driven.send("instead", "interrupt")
    assert waits == {"accepted": "queued", "queued_id": "id of instead"}
    assert driven.waiting() == ["instead", "later"]
    await driven.hand_on()
    assert driven.runner.sent == ["first", "instead"]


# ----------------------------------------------------------- the resume prompt


async def test_the_resume_prompt_never_steers_claude(driven: Driven) -> None:
    assert (await driven.send("Continue.", source="resume"))["accepted"] == "queued"
    assert driven.runner.steered == []
    await driven.hand_on()
    assert driven.runner.sources == ["remote", "resume"]


async def test_the_resume_prompt_steers_the_other_agents_as_it_did(driven: Driven) -> None:
    driven.entry.session.agent = "codex"
    assert await driven.send("Continue.", source="resume") == {"accepted": "steered"}
