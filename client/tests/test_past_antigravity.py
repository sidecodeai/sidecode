"""A81: Antigravity's older conversations, out of the list `agy` gives."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.antigravity import plugin
from rc_client.agents.antigravity.past import EARLIER_ROWS
from rc_client.agents.antigravity.service import AntigravityService
from rc_client.errors import RcError
from tests.agy_helpers import Peer, fake_agy
from tests.helpers import event_validator
from tests.past_helpers import JUNE, MINUTE, Device, infos, iso


def listed(session_id: str, title: str, at: int, cwd: str = "/work/app") -> dict[str, Any]:
    return {"sessionId": session_id, "cwd": cwd, "title": title, "updatedAt": iso(at)}


@pytest.fixture
async def service(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AntigravityService]:
    built = AntigravityService()
    monkeypatch.setattr(plugin, "SERVICE", built)
    yield built
    await built.lister.close()


def device_with(tmp_path: Path, **config: Any) -> tuple[Device, Peer]:
    binary, peer = fake_agy(tmp_path, **config)
    return Device(tmp_path, infos(path=binary)), peer


async def test_the_list_agy_gives_is_the_answer(
    tmp_path: Path, service: AntigravityService
) -> None:
    device, peer = device_with(
        tmp_path,
        list=[
            listed("s1", "Fix the auth test", JUNE),
            listed("s2", "Docs", JUNE + MINUTE, "/work/auth"),
            listed("s3", "Other", JUNE + 2 * MINUTE),
        ],
    )
    page = await device.page("antigravity", query="auth", limit=1)
    assert page["sessions"] == [
        {
            "session_id": "s2",
            "agent": "antigravity",
            "cwd": "/work/auth",
            "title": "Docs",
            "updated_at": JUNE + MINUTE,
            "listed": False,
        }
    ]
    rest = await device.page("antigravity", query="auth", limit=1, cursor=page["next"])
    assert [row["session_id"] for row in rest["sessions"]] == ["s1"] and "next" not in rest
    assert peer.methods().count("session/list") == 1, "a page is taken out of what was read last"


async def test_an_opened_conversation_says_when_its_rows_come(
    tmp_path: Path, service: AntigravityService
) -> None:
    device, peer = device_with(tmp_path, list=[listed("s1", "Fix the auth test", JUNE)])
    session = await device.open("s1", "antigravity")
    assert (session["title"], session["updated_at"]) == ("Fix the auth test", JUNE)
    [notice] = await device.history("s1")
    assert (notice["kind"], notice["level"], notice["text"]) == ("notice", "info", EARLIER_ROWS)
    event_validator().validate(notice)
    assert not {"session/load", "session/resume", "session/prompt"} & set(peer.methods())


async def test_nobody_signed_in_has_no_list(tmp_path: Path, service: AntigravityService) -> None:
    device, _ = device_with(tmp_path, signed_out=True)
    with pytest.raises(RcError) as refused:
        await device.page("antigravity")
    assert refused.value.code == "agent_unavailable"
