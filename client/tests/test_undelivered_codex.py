"""A message Codex did not get is said to be undelivered, below its bubble."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.base import undelivered
from rc_client.agents.codex.adapter import CodexRunner
from rc_client.agents.codex.daemon.rpc import DaemonClient
from rc_client.agents.codex.errors import CodexError
from rc_client.agents.codex.models import parse_catalog
from rc_client.errors import RcError
from tests.test_cancelled_sends import Published, channel
from tests.test_codex_daemon_sessions import THREAD, Harness, started
from tests.test_codex_daemon_sessions import harness as harness

REFUSED = CodexError("no turn", -32000)
GONE = RcError("agent_unavailable", "the connection closed")
LATE = RcError("timeout", "codex turn/start timed out")


def failing(failure: RcError, request: Callable[..., Awaitable[Any]] | None = None) -> Any:
    """A Codex whose `turn/start` ends like that, and which answers all else."""

    async def answer(method: str, params: dict[str, Any], **kwargs: Any) -> Any:
        if method == "turn/start":
            raise failure
        return await request(method, params, **kwargs) if request is not None else {}

    return answer


async def sent_through_the_daemon(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, failure: RcError
) -> list[str]:
    """What stands below a message whose `turn/start` ends like that."""
    client = harness.service.client
    monkeypatch.setattr(client, "request", failing(failure, client.request))

    with pytest.raises(RcError) as refused:
        await harness.hub.send({"id": "req-1", "session_id": THREAD, "text": "go"})

    assert refused.value is failure
    assert [event["text"] for event in harness.events("user_message")] == ["go"]
    return [event["text"] for event in harness.events("notice")]


@pytest.mark.parametrize(
    ("failure", "said"), [(REFUSED, [undelivered(REFUSED)]), (GONE, []), (LATE, [])]
)
async def test_the_shared_daemon_may_have_what_it_did_not_refuse(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, failure: RcError, said: list[str]
) -> None:
    """It works on when the connection goes, and the turn is seen once the device is back."""
    await started(harness, loaded=[THREAD])
    assert await sent_through_the_daemon(harness, monkeypatch, failure) == said


async def test_a_daemon_that_is_not_there_has_nothing(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    await started(harness, loaded=[THREAD])
    monkeypatch.setattr(DaemonClient, "connected", property(lambda client: False))
    assert await sent_through_the_daemon(harness, monkeypatch, GONE) == [undelivered(GONE)]


@pytest.mark.parametrize(
    ("failure", "said"),
    [(REFUSED, [undelivered(REFUSED)]), (GONE, [undelivered(GONE)]), (LATE, [])],
)
async def test_an_app_server_of_its_own_loses_a_message_as_it_ends(
    tmp_path: Path, failure: RcError, said: list[str]
) -> None:
    published = Published()
    runner = CodexRunner(
        channel(tmp_path, "codex", published),
        binary="/bin/codex",
        cwd=str(tmp_path),
        catalog=parse_catalog([]),
    )

    class Server:
        request = staticmethod(failing(failure))

    runner._server = Server()  # type: ignore[assignment]
    runner._thread_id = "t1"

    with pytest.raises(RcError) as refused:
        await runner.send("go", block_id="req-1")

    assert refused.value is failure
    assert [event["text"] for event in published.events("user_message")] == ["go"]
    assert [event["text"] for event in published.events("notice")] == said
    assert not runner.busy
    runner.channel.registry.close()
