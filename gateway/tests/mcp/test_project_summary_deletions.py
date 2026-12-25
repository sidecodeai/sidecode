"""A74: the routes that remove a computer or an account take its project summaries with it."""

from __future__ import annotations

import sqlite3

import pytest

from rc_gateway.board.policy import QUOTA_EXCEEDED, BoardRefusal
from rc_gateway.state import GatewayState
from rc_gateway.summaries.store import SummaryStore

from ..conftest import MEMBER_PASSWORD
from ..summaries.fakes import FakeModel, settle
from .computer import SESSION, computer
from .projects import FOLDER, SECOND, exchange, make_summaries, on_disk, open_session, tells
from .sdk import call, grant_token, http_client, mcp_client, running, signed_in


@pytest.fixture
def gateway(state: GatewayState) -> GatewayState:
    make_summaries(state, FakeModel())
    return state


async def test_a_computers_and_an_accounts_end_take_the_summaries(gateway: GatewayState) -> None:
    """Each with the summaries of others left alone."""
    await gateway.users.create("bob", MEMBER_PASSWORD, "member")

    async def left() -> set[tuple[str, str]]:
        await settle()
        return {(row.username, row.session_id) for row in await on_disk(gateway)}

    async with (
        running(gateway) as app,
        computer(gateway) as first,
        computer(gateway) as second,
        computer(gateway, "bob") as bobs,
    ):
        everyone = (("admin", first, SESSION), ("admin", second, SECOND), ("bob", bobs, "bobs"))
        for _, device, session_id in everyone:
            tells(device, {session_id: exchange("one", "two")})
            await open_session(device, session_id)
        for username in ("admin", "bob"):
            async with mcp_client(app, await grant_token(gateway, username)) as client:
                await call(client, "get_project_summary", folder=FOLDER)
        assert await left() == {("admin", SESSION), ("admin", SECOND), ("bob", "bobs")}
        async with http_client(app, await signed_in(app)) as admin:
            removed = await admin.delete(f"/api/devices/{second.device_id}")
            assert removed.status_code in (200, 204)
            assert await left() == {("admin", SESSION), ("bob", "bobs")}
            deleted = await admin.delete("/api/users/bob")
            assert deleted.status_code == 200
            assert await left() == {("admin", SESSION)}


async def test_whoever_has_a_deleted_accounts_name_next_starts_afresh(state: GatewayState) -> None:
    model = FakeModel()
    make_summaries(state, model)
    model.session_script = [BoardRefusal(QUOTA_EXCEEDED)]
    async with running(state) as app:
        for told in (("behind", QUOTA_EXCEEDED), ("current", None)):
            assert await state.users.create("bob", MEMBER_PASSWORD, "member") is None
            async with computer(state, "bob") as device:
                tells(device, {SESSION: exchange("one", "two")})
                await open_session(device)
                async with mcp_client(app, await grant_token(state, "bob")) as client:
                    result = await call(client, "get_project_summary", folder=FOLDER)
            [row] = result.structured_content["sessions"]
            assert (row["summary_status"], row["reason"]) == told
            async with http_client(app, await signed_in(app)) as admin:
                assert (await admin.delete("/api/users/bob")).status_code == 200


async def test_a_removed_computers_summaries_are_gone_before_the_answer(
    gateway: GatewayState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its sessions leave one by one, whose deletions nobody waits for and which may fail."""

    def fail(store: SummaryStore, session_ids: tuple[str, ...]) -> None:
        raise sqlite3.OperationalError("database is locked")

    async with running(gateway) as app, computer(gateway) as device:
        tells(device, {SESSION: exchange("one", "two")})
        await open_session(device)
        async with mcp_client(app, await grant_token(gateway)) as client:
            await call(client, "get_project_summary", folder=FOLDER)
        assert [row.session_id for row in await on_disk(gateway)] == [SESSION]
        monkeypatch.setattr(SummaryStore, "_discard", fail)
        async with http_client(app, await signed_in(app)) as admin:
            removed = await admin.delete(f"/api/devices/{device.device_id}")
        assert removed.status_code in (200, 204)
        assert await on_disk(gateway) == ()
