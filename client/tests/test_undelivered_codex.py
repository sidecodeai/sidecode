"""A message Codex refused is said to be undelivered, below its bubble."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.base import UNDELIVERED
from rc_client.agents.codex.adapter import CodexRunner
from rc_client.agents.codex.models import parse_catalog
from rc_client.errors import ErrorCode, RcError
from tests.test_cancelled_sends import Published, channel
from tests.test_codex_daemon_sessions import THREAD, Harness, started
from tests.test_codex_daemon_sessions import harness as harness

# What each failure says of the message: one that was not answered in time may have arrived.
ENDS: list[tuple[ErrorCode, list[str]]] = [("agent_unavailable", [UNDELIVERED]), ("timeout", [])]


def failing(code: ErrorCode, request: Callable[..., Awaitable[Any]] | None = None) -> Any:
    """A Codex whose `turn/start` fails that way, and which answers all else."""

    async def answer(method: str, params: dict[str, Any], **kwargs: Any) -> Any:
        if method == "turn/start":
            raise RcError(code, "no turn")
        return await request(method, params, **kwargs) if request is not None else {}

    return answer


@pytest.mark.parametrize(("code", "said"), ENDS)
async def test_through_the_shared_daemon(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, code: ErrorCode, said: list[str]
) -> None:
    await started(harness, loaded=[THREAD])
    client = harness.service.client
    monkeypatch.setattr(client, "request", failing(code, client.request))

    with pytest.raises(RcError, match="no turn"):
        await harness.hub.send({"id": "req-1", "session_id": THREAD, "text": "go"})

    assert [event["text"] for event in harness.events("user_message")] == ["go"]
    assert [event["text"] for event in harness.events("notice")] == said


@pytest.mark.parametrize(("code", "said"), ENDS)
async def test_through_an_app_server_of_its_own(
    tmp_path: Path, code: ErrorCode, said: list[str]
) -> None:
    published = Published()
    runner = CodexRunner(
        channel(tmp_path, "codex", published),
        binary="/bin/codex",
        cwd=str(tmp_path),
        catalog=parse_catalog([]),
    )

    class Server:
        request = staticmethod(failing(code))

    runner._server = Server()  # type: ignore[assignment]
    runner._thread_id = "t1"

    with pytest.raises(RcError, match="no turn"):
        await runner.send("go", block_id="req-1")

    assert [event["text"] for event in published.events("user_message")] == ["go"]
    assert [event["text"] for event in published.events("notice")] == said
    assert not runner.busy
    runner.channel.registry.close()
