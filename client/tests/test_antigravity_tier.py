"""The Antigravity account's tier, as `agy` names it when a conversation opens (A68, 4.2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.antigravity import catalog, plugin
from rc_client.agents.antigravity.opening import Kind, Opening
from rc_client.agents.antigravity.options import Running
from rc_client.agents.antigravity.service import AntigravityService
from rc_client.agents.antigravity.tier import tier_name
from rc_client.agents.registry import DetectContext
from rc_client.errors import RcError
from rc_client.models import Choice
from tests.agy_helpers import SESSION, Peer, Recorder, entry_for, fake_agy, runner_for

QUOTA = DetectContext(limits=True)
PLAIN = DetectContext()
STARTER = "Antigravity Starter Quota"
LISTED = {
    "sessionId": SESSION,
    "cwd": "/work",
    "title": "Listed",
    "updatedAt": "2026-11-22T11:19:33Z",
}


def answer(meta: Any) -> dict[str, Any]:
    return {"sessionId": SESSION, "_meta": meta}


@pytest.fixture
def agy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, Peer]:
    binary, peer = fake_agy(tmp_path, list=[LISTED])
    monkeypatch.setenv("RC_ANTIGRAVITY_BIN", binary)
    return binary, peer


async def account(context: DetectContext = QUOTA) -> dict[str, Any] | None:
    info = await plugin.detect(context)
    if info.accounts is None:
        return None
    assert len(info.accounts) == 1
    return info.accounts[0].to_dict()


async def open_once(
    tmp_path: Path, binary: str, service: AntigravityService, opening: Opening
) -> None:
    entry = entry_for(tmp_path, Recorder(), session_id=opening.session_id or "temp-1")
    runner = runner_for(entry, binary, opening=opening, service=service)
    await runner.start()
    await runner.close()


def stored() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(catalog.store_path().read_bytes())
    return data


def test_an_answer_names_the_tier_in_agy_s_own_words() -> None:
    full = {"name": STARTER, "id": "free-tier", "upgradeUri": "https://example.com/upgrade"}
    assert tier_name(answer({"antigravity": {"tier": full}})) == STARTER
    assert tier_name(answer({"antigravity": {"tier": {"name": " Spaced  Words "}}})) == (
        " Spaced  Words "
    )
    for meta in (
        None,
        "tier",
        {},
        {"antigravity": True},
        {"antigravity": {"tier": True}},
        {"antigravity": {"tier": {"id": "free-tier"}}},
        {"antigravity": {"tier": {"name": 7}}},
        {"antigravity": {"tier": {"name": "  "}}},
        {"other": {"tier": {"name": STARTER}}},
    ):
        assert tier_name(answer(meta)) is None, meta
    assert tier_name({"sessionId": SESSION}) is None


async def test_a_new_session_s_tier_rides_on_the_device_agents_reply(
    tmp_path: Path, agy: tuple[str, Peer]
) -> None:
    binary, peer = agy
    before = await account()
    assert before is not None and "tier" not in before
    # Nothing is opened only to learn the tier: no `agy acp` runs, let alone `session/new`.
    assert [start["argv"] for start in peer.starts() if start["argv"][:1] == ["acp"]] == []
    assert "session/new" not in peer.methods()

    await open_once(tmp_path, binary, plugin.SERVICE, Opening("new"))

    after = await account()
    assert after is not None
    assert after["tier"] == STARTER
    assert (after["provider"], after["method"]) == ("google", "account")
    assert "plan" not in after and "email" not in after
    assert len(after["limits"]) == 4
    # `hello` and `agents.updated` still carry no Antigravity account.
    assert await account(PLAIN) is None


async def test_the_tier_outlives_a_restart_in_the_device_s_own_state(
    tmp_path: Path, agy: tuple[str, Peer], monkeypatch: pytest.MonkeyPatch
) -> None:
    binary, _ = agy
    await open_once(tmp_path, binary, plugin.SERVICE, Opening("new"))
    assert stored()["tier"] == STARTER
    # A new daemon: a new service, nothing in memory, the same state folder.
    monkeypatch.setattr(plugin, "SERVICE", AntigravityService())
    found = await account()
    assert found is not None and found["tier"] == STARTER


@pytest.mark.parametrize("kind", ["resume", "load"])
async def test_a_later_answer_replaces_the_tier_and_one_without_leaves_it(
    tmp_path: Path, agy: tuple[str, Peer], kind: Kind
) -> None:
    binary, peer = agy
    service = AntigravityService()
    catalog.remember_tier(STARTER)
    peer.configure(tier="Another Tier")
    await open_once(tmp_path, binary, service, Opening(kind, SESSION))
    assert catalog.load().tier == "Another Tier"

    peer.configure(tier=None)
    await open_once(tmp_path, binary, service, Opening(kind, SESSION))
    assert catalog.load().tier == "Another Tier"
    await service.lister.close()


async def test_an_agy_that_names_no_tier_leaves_the_account_without_one(
    tmp_path: Path, agy: tuple[str, Peer]
) -> None:
    binary, peer = agy
    peer.configure(tier=None)
    await open_once(tmp_path, binary, plugin.SERVICE, Opening("new"))
    found = await account()
    assert found is not None and "tier" not in found


async def test_a_list_that_finds_nobody_signed_in_forgets_the_tier(
    agy: tuple[str, Peer],
) -> None:
    binary, peer = agy
    catalog.remember_tier(STARTER)
    peer.configure(signed_out=True)
    with pytest.raises(RcError):
        await plugin.SERVICE.fresh_list(binary)
    assert catalog.load().tier is None and stored()["tier"] is None
    assert (await plugin.detect(QUOTA)).accounts == []

    # Signed in again, perhaps as somebody else: no tier until a session's answer names one.
    peer.configure(signed_out=False)
    await plugin.SERVICE.fresh_list(binary)
    found = await account()
    assert found is not None and "tier" not in found
    await plugin.SERVICE.lister.close()


async def test_the_tier_stands_beside_a_usage_query_that_failed(
    agy: tuple[str, Peer],
) -> None:
    _, peer = agy
    peer.configure(usage_fails=True)
    catalog.remember_tier(STARTER)
    found = await account()
    assert found is not None
    assert found["tier"] == STARTER
    assert found["limits_error"] and "limits" not in found


def test_the_tier_and_what_detection_reports_are_kept_apart() -> None:
    catalog.remember_tier(STARTER)
    assert catalog.load().models == [] and catalog.load().tier == STARTER
    started = Running(
        models=[Choice("gemini-4-neon", "Gemini 4 Neon")], model="gemini-4-neon", mode="default"
    )
    assert catalog.remember(started) is True
    assert catalog.load().tier == STARTER, "what a session was offered keeps the tier"
    assert catalog.remember(started) is False
    catalog.remember_tier("Another Tier")
    kept = catalog.load()
    assert [choice.id for choice in kept.models] == ["gemini-4-neon"]
    assert kept.tier == "Another Tier"
    assert catalog.remember(started) is False, "a new tier is no news for detection"
