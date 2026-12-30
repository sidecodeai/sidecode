"""A81: `device.sessions` and `session.open` as the device answers them."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents import registry as agent_registry
from rc_client.agents.past import OpenedSession
from rc_client.agents.registry import PastSpec
from rc_client.config import MirrorConfig
from rc_client.daemon import AGENT_REQUESTS, Daemon
from rc_client.errors import RcError
from rc_client.models import Session, now_ms
from rc_client.sessions import titles
from rc_client.sessions.channel import SessionChannel
from rc_client.sessions.mirror import MirrorService
from rc_client.sessions.offsets import offset_key
from tests.helpers import load_fixture, object_validator
from tests.past_helpers import (
    AGENTS,
    DEVICE,
    JUNE,
    MINUTE,
    Device,
    assistant,
    infos,
    text,
    transcript,
    user,
)
from tests.test_first_hello import device_config


def three_sessions() -> None:
    transcript("s1", [user("Fix the auth test")], at=JUNE + 1 * MINUTE)
    transcript("s2", [user("Write the docs")], at=JUNE + 2 * MINUTE, cwd="/work/auth", folder="-a")
    transcript("s3", [user("Auth: rotate the keys")], at=JUNE + 3 * MINUTE)


async def refused(call: Any) -> str:
    with pytest.raises(RcError) as error:
        await call
    return error.value.code


# -------------------------------------------------------------------- listing


async def test_a_page_has_the_shape_of_the_contract(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    reply = await device.page(limit=2)
    fixture = load_fixture("app/reply.device.sessions.json")["result"]
    assert reply.keys() == fixture.keys()
    assert reply["sessions"][0] == {
        "session_id": "s3",
        "agent": "claude",
        "cwd": "/work/app",
        "title": "Auth: rotate the keys",
        "updated_at": JUNE + 3 * MINUTE,
        "created_at": JUNE,
        "branch": "main",
        "listed": False,
    }
    assert reply["sessions"][0].keys() == fixture["sessions"][0].keys()


async def test_every_session_is_on_one_page_and_the_last_one_has_no_next(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    first = await device.page(limit=2)
    second = await device.page(limit=2, cursor=first["next"])
    pages = [[row["session_id"] for row in page["sessions"]] for page in (first, second)]
    assert pages == [["s3", "s2"], ["s1"]]
    assert "next" not in second


async def test_a_search_goes_through_titles_and_folders_whatever_the_case(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    assert await device.titles(query="AUTH") == [
        "Auth: rotate the keys",
        "Write the docs",
        "Fix the auth test",
    ]
    assert await device.titles(query=" auth  docs ") == ["Write the docs"]
    assert await device.titles(cwd="/work/auth") == ["Write the docs"]
    assert await device.titles(cwd="/work") == []


async def test_a_cursor_belongs_to_the_request_it_came_from(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    cursor = (await device.page(limit=1, query="auth"))["next"]
    assert "/work" not in cursor
    assert len((await device.page(limit=5, query="auth", cursor=cursor))["sessions"]) == 2
    for other in ({}, {"query": "docs"}, {"query": "auth", "cwd": "/work/app"}):
        assert await refused(device.page(limit=1, cursor=cursor, **other)) == "bad_request"
    assert await refused(device.page("grok", query="auth", cursor=cursor)) == "bad_request"
    for broken in ("", "x", "%%%", cursor[:-4], 7, "bnVsbA"):
        assert await refused(device.page(query="auth", cursor=broken)) == "bad_request"


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 51},
        {"limit": "9"},
        {"limit": True},
        {"query": "x" * 201},
        {"query": 7},
        {"cwd": ""},
        {"cwd": ["/work"]},
    ],
)
async def test_parameters_out_of_range_are_refused(tmp_path: Path, params: dict[str, Any]) -> None:
    assert await refused(Device(tmp_path).page(**params)) == "bad_request"


async def test_a_page_has_30_sessions_when_nobody_says_how_many(tmp_path: Path) -> None:
    for number in range(35):
        transcript(f"s{number}", [user(f"Number {number}")], at=JUNE + number)
    device = Device(tmp_path)
    assert len((await device.page())["sessions"]) == 30
    assert len((await device.page(limit=50))["sessions"]) == 35


async def test_a_session_of_the_list_says_so_and_has_the_name_a_person_gave_it(
    tmp_path: Path,
) -> None:
    three_sessions()
    device = Device(tmp_path)
    await device.open("s1")
    await titles.from_user(device.hub.entry("s1").channel, "The flaky one")
    await device.open("s2")
    await device.hub.archive({"session_id": "s2", "archived": True})
    rows = {row["session_id"]: row for row in (await device.page())["sessions"]}
    assert (rows["s1"]["title"], rows["s1"]["listed"]) == ("The flaky one", True)
    assert "archived" not in rows["s1"] and "archived" not in rows["s3"]
    assert (rows["s2"]["listed"], rows["s2"]["archived"]) == (True, True)
    assert await device.titles(query="flaky") == ["The flaky one"]


async def test_an_agent_that_cannot_be_asked(tmp_path: Path) -> None:
    device = Device(tmp_path)
    for ask in (device.page, lambda agent: device.open("s1", agent)):
        device.agents = infos(capabilities=["history"])
        assert await refused(ask("claude")) == "unsupported"
        device.agents = infos(available=False)
        assert await refused(ask("claude")) == "agent_unavailable"
        device.agents = []
        assert await refused(ask("claude")) == "agent_unavailable"
        assert await refused(ask("")) == "bad_request"


async def test_every_agent_with_the_capability_has_both_hooks() -> None:
    for agent in AGENTS:
        plugin: Any = await agent_registry.load(agent)
        assert "past_sessions" in plugin.CAPABILITIES
        assert callable(plugin.past_sessions) and callable(plugin.open_past)


# -------------------------------------------------------------------- opening


async def test_an_opened_session_is_one_of_the_list_that_nobody_holds(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    session = await device.open("s1")
    assert session == {
        **session,
        "session_id": "s1",
        "device_id": DEVICE,
        "agent": "claude",
        "title": "Fix the auth test",
        "cwd": "/work/app",
        "state": "idle",
        "control": "none",
        "origin": "terminal",
        "created_at": JUNE,
        "updated_at": JUNE + MINUTE,
        "archived": False,
        "last_seq": 1,
    }
    object_validator("Session").validate(session)
    assert device.said("session.updated") == [{"type": "session.updated", "session": session}]
    assert device.said("session.event") == [], "its history is asked for, never sent"


async def test_the_session_is_said_before_the_reply(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    order: list[str] = []

    async def publish(frame: dict[str, Any]) -> None:
        order.append(str(frame["type"]))

    device.hub.publish = publish
    await device.open("s1")
    order.append("reply")
    assert order == ["session.updated", "reply"]


async def test_opening_twice_changes_nothing(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    first, second = await asyncio.gather(device.open("s1"), device.open("s1"))
    assert first == second == await device.open("s1")
    assert len(await device.history("s1")) == 1


async def test_an_archived_session_is_taken_out_of_the_archive_where_it_stood(
    tmp_path: Path,
) -> None:
    three_sessions()
    device = Device(tmp_path)
    await device.open("s1")
    entry = device.hub.entry("s1")
    entry.session.archived, entry.session.state = True, "stopped"
    session = await device.open("s1")
    assert (session["archived"], session["state"]) == (False, "idle")
    assert session["updated_at"] == JUNE + MINUTE
    assert device.said("session.updated")[-1]["session"] == session


async def test_a_session_there_is_not_or_of_another_agent_is_not_found(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    await device.open("s1")
    assert await refused(device.open("nowhere")) == "not_found"
    assert await refused(device.open("s1", "grok")) == "not_found"
    assert await refused(device.open("")) == "bad_request"
    assert set(device.hub.entries) == {"s1"}


async def test_a_session_of_the_list_without_its_history_gets_it(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    device.hub.register_mirrored(
        Session(session_id="s1", device_id=DEVICE, agent="claude", cwd="/work/app", updated_at=5)
    )
    session = await device.open("s1")
    assert (session["updated_at"], session["last_seq"]) == (5, 1)
    assert [event["text"] for event in await device.history("s1")] == ["Fix the auth test"]


async def test_a_session_removed_from_the_list_opens_as_its_agent_has_it(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    await device.open("s1")
    await titles.from_user(device.hub.entry("s1").channel, "The flaky one")
    await device.hub.delete({"session_id": "s1"})
    assert (await device.open("s1"))["title"] == "Fix the auth test"
    assert not titles.pinned(device.registry, "s1")
    assert len(await device.history("s1")) == 1


async def test_a_request_that_is_given_up_leaves_the_session_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    three_sessions()
    device = Device(tmp_path)
    reading, go_on = asyncio.Event(), asyncio.Event()
    plugin: Any = await agent_registry.load("claude")
    real = plugin.open_past

    async def slow(spec: PastSpec, session_id: str) -> OpenedSession | None:
        reading.set()
        await go_on.wait()
        found: OpenedSession | None = await real(spec, session_id)
        return found

    monkeypatch.setattr(plugin, "open_past", slow)
    request = asyncio.create_task(device.open("s1"))
    await reading.wait()
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request
    go_on.set()
    await asyncio.wait_for(asyncio.gather(*device.past._opening), 5)
    assert len(await device.history("s1")) == 1
    assert device.said("session.updated")


# ------------------------------------------------- the files, after the opening


async def scan(mirror: MirrorService) -> None:
    await mirror.scan_once()
    await mirror.tail_once()


async def test_an_opened_file_is_not_followed_until_somebody_writes_to_it(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    mirror = MirrorService(device.hub, MirrorConfig(max_sessions=5, max_age_days=14))
    await device.open("s1")
    await scan(mirror)
    assert "s1" not in mirror._claude

    more = [user("Go on", now_ms(), "u9"), assistant(text("Going."), now_ms(), "m9")]
    transcript("s1", more, at=now_ms())
    await scan(mirror)
    said = [event["text"] for event in await device.history("s1")]
    assert said == ["Fix the auth test", "Go on", "Going."], "nothing twice, nothing lost"


@pytest.mark.parametrize("before", [None, "7"], ids=["not in the list", "listed and read so far"])
async def test_an_opening_that_fails_leaves_no_mark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, before: str | None
) -> None:
    """A mark at the end of the file would keep the next reader from all that is before it."""

    async def fails(self: SessionChannel, events: Any) -> None:
        raise OSError("disk is full")

    three_sessions()
    device = Device(tmp_path)
    if before is not None:
        device.hub.register_mirrored(Session("s1", DEVICE, "claude", "/work/app"))
        device.registry.set_kv(offset_key("s1"), before)
    with monkeypatch.context() as patch:
        patch.setattr(SessionChannel, "restore", fails)
        with pytest.raises(OSError):
            await device.open("s1")
    assert ("s1" in device.hub.entries) == (before is not None)
    assert device.registry.get_kv(offset_key("s1")) == before

    transcript("s1", [user("Go on", now_ms(), "u9")], at=now_ms())
    await device.open("s1")
    said = [event["text"] for event in await device.history("s1")]
    assert said == ["Fix the auth test", "Go on"]


# ----------------------------------------------------------------- the daemon


async def test_both_requests_wait_for_the_agent_they_name(monkeypatch: pytest.MonkeyPatch) -> None:
    daemon = Daemon(device_config())
    try:
        for kind in ("device.sessions", "session.open"):
            assert kind in AGENT_REQUESTS and kind in daemon._requests()
            assert daemon._acting_agent(kind, {"agent": "grok", "session_id": "s1"}) == "grok"
    finally:
        daemon.registry.close()


async def test_the_worked_examples_are_requests_the_device_takes(tmp_path: Path) -> None:
    three_sessions()
    device = Device(tmp_path)
    ask = load_fixture("device/forwarded/device.sessions.json")
    assert [row["session_id"] for row in (await device.past.listing(ask))["sessions"]] == ["s1"]
    opening = load_fixture("device/forwarded/session.open.json")
    transcript(opening["session_id"], [user("Hello")])
    assert (await device.past.open(opening))["session"]["title"] == "Hello"
