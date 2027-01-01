"""What a pi sees of a client that stops, for an update as for any other reason.

A pi in a terminal goes on without the client and dials the next one, so the stop waits for no pi
and says nothing for one. A pi this device runs ends with it, and a tool call that one is holding
for an answer must not run because nobody can give it any more.
"""

from __future__ import annotations

import asyncio
from typing import Any, cast

from rc_client.agents.pi import frames
from rc_client.agents.pi.adapter import PiRunner
from rc_client.agents.pi.rpc import PiProcess
from rc_client.models import Session
from tests.test_pi_extension import SESSION, Bench, FakeExtension, bench, connect, settle

__all__ = ["bench"]


async def test_the_socket_closes_while_a_pi_is_attached(bench: Bench) -> None:
    """Every pi that is open holds its connection, and the daemon has to be able to stop."""
    extension = await connect(bench)
    await extension.hello()
    async with asyncio.timeout(5):
        await bench.server.stop()
    assert await extension.reader.read() == b""


async def test_a_client_that_stops_says_nothing_of_a_pi_in_a_terminal(bench: Bench) -> None:
    extension = await connect(bench)
    await extension.hello()
    await extension.event({"type": "agent_start"})
    await settle()
    session = bench.entry().session
    assert session.state == "running"
    bench.hub.begin_close()
    bench.frames.clear()
    await bench.hub.close()
    await bench.server.stop()
    assert bench.frames == []
    assert session.state == "running"


class Child:
    """The `pi --mode rpc` child of a session, and what its extension had heard when it ended."""

    def __init__(self, extension: FakeExtension) -> None:
        self.extension = extension
        self.heard: dict[str, Any] | None = None

    async def close(self) -> None:
        self.heard = await self.extension.receive()


async def child_of(bench: Bench) -> tuple[FakeExtension, Child]:
    """A session whose pi this device runs, with that pi's extension on the socket."""
    entry = bench.hub.register_mirrored(
        Session(session_id=SESSION, device_id="dev-1", agent="pi", cwd="/repo")
    )
    runner = PiRunner(entry.channel, binary="/bin/pi", cwd="/repo", session_id=SESSION)
    entry.runner = runner
    bench.service.expect(runner)
    extension = await connect(bench)
    await extension.hello(mode=frames.RPC)
    child = Child(extension)
    runner._process = cast(PiProcess, child)
    return extension, child


async def test_a_tool_call_held_for_an_answer_is_refused_before_its_pi_is_ended(
    bench: Bench,
) -> None:
    """Left without an answer, the extension lets the tool run as soon as its link goes."""
    extension, child = await child_of(bench)
    await extension.send(
        {"type": frames.ASK, "id": "x1", "tool": "bash", "input": {"command": "rm build"}}
    )
    await settle()
    bench.hub.begin_close()
    await bench.hub.close()
    await bench.server.stop()
    assert child.heard == {"type": frames.ANSWER, "id": "x1", "decision": "deny"}
    assert await extension.reader.read() == b""
    assert [event["status"] for event in bench.events("approval")] == ["pending", "expired"]
