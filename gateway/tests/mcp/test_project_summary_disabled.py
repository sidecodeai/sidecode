"""A74: disabling an account ends the summaries being made for it, and enabling it goes on."""

from __future__ import annotations

import asyncio

from rc_gateway.connections import DeviceConnection
from rc_gateway.state import GatewayState

from ..board.fakes import person
from ..conftest import MEMBER_PASSWORD, FakeSocket
from ..summaries.fakes import FakeModel, settle, until
from .computer import SESSION, computer
from .projects import FOLDER, make_summaries, on_disk, open_session, tells
from .sdk import call, grant_token, http_client, mcp_client, running, signed_in


async def test_a_disabled_accounts_summary_stops_and_goes_on_once_it_is_enabled(
    state: GatewayState,
) -> None:
    model = FakeModel()
    make_summaries(state, model)
    await state.users.create("bob", MEMBER_PASSWORD, "member")
    # One page of the history, which takes three model calls. The second of them is held.
    messages = [person(seq, f"word {seq} " + "x" * 4000) for seq in range(1, 61)]
    second_part = model.holding["word 40 "] = asyncio.Event()
    async with (
        running(state) as app,
        computer(state, "bob") as device,
        http_client(app, await signed_in(app)) as admin,
    ):

        async def switch(to: str) -> None:
            answer = await admin.patch("/api/users/bob", json={"state": to})
            assert answer.status_code == 200, answer.text

        tells(device, {SESSION: messages})
        await open_session(device, last_seq=60)
        async with mcp_client(app, await grant_token(state, "bob")) as client:
            await call(client, "get_project_summary", folder=FOLDER, timeout_seconds=0)
            await until(lambda: len(model.session_calls) == 2)
            await switch("disabled")
        second_part.set()
        await settle()
        assert (len(model.session_calls), model.active) == (2, 0)
        [kept] = await on_disk(state)
        assert (kept.username, kept.through_seq, kept.failures) == ("bob", 26, 0)

        await switch("active")
        device.connection = DeviceConnection(FakeSocket(), device.device_id)  # type: ignore[arg-type]
        await device.connect()
        async with mcp_client(app, await grant_token(state, "bob")) as client:
            result = await call(client, "get_project_summary", folder=FOLDER)
    assert result.structured_content["status"] == "current"
    assert [asked["after_seq"] for asked in device.sent("session.history")] == [0, 26]
    assert len(model.session_calls) == 4
