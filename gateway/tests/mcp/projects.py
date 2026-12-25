"""Helpers for the project summary's tests: a gateway that makes summaries, and conversations."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from rc_gateway.board.policy import OperatorPolicy
from rc_gateway.state import GatewayState
from rc_gateway.summaries import mount_summaries
from rc_gateway.summaries.store import STORE_FILE, SummaryRow, SummaryStore

from ..board.fakes import person, reply
from ..summaries.fakes import FakeModel, written
from .computer import SESSION, FakeComputer

Frame = dict[str, Any]

FOLDER = "/Users/me/dev/gateway"
SECOND = "bbbbbbbb-0000-4000-8000-0000000000b2"


def make_summaries(
    state: GatewayState, model: FakeModel, *, clock: Callable[[], float] = time.time
) -> None:
    """Turn the feature on, as ``SUMMARY_MODEL`` does, with a model the test plays."""
    assert mount_summaries(state, policy=OperatorPolicy(model), clock=clock) is not None


async def on_disk(state: GatewayState) -> tuple[SummaryRow, ...]:
    """The summaries the gateway keeps."""
    if state.summaries is not None:
        await written(state.summaries)
    store = SummaryStore(state.config.db_path(STORE_FILE))
    rows = await store.load()
    await store.close()
    return rows


async def open_session(device: FakeComputer, session_id: str = SESSION, **fields: Any) -> None:
    """The computer reports a session a terminal holds, two messages into its conversation."""
    await device.publish(session_id, **{"control": "terminal", "last_seq": 2, **fields})


def exchange(*texts: str) -> list[Frame]:
    """The person says something and the agent answers, and so on."""
    return [person(seq, text) if seq % 2 else reply(seq, text) for seq, text in enumerate(texts, 1)]


def tells(device: FakeComputer, conversations: dict[str, list[Frame]]) -> None:
    """The computer answers ``session.history`` forwards from ``after_seq``, as a real one does."""

    def page(request: Frame) -> Frame:
        events = conversations.get(request["session_id"], [])
        newer = [event for event in events if event["seq"] > request.get("after_seq", 0)]
        limit = request["limit"]
        return {"events": newer[:limit], "has_more": len(newer) > limit}

    device.answers["session.history"] = page
