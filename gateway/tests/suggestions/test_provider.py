"""A83: a gateway that starts under a new ``SUGGEST_PROVIDER_NAME`` asks every account again, and
leaves the task board's permission alone, whose provider has a name of its own (A65)."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rc_gateway.app import build_state, create_app
from rc_gateway.preference_store import PreferenceStore
from rc_gateway.provider_names import ProviderNames

from ..conftest import PASSWORD, make_config, sign_in

#: Whose suggested replies are on before a start.
ON = {"admin": True, "dana": True, "erin": False}


def preferences(data_dir: Path) -> PreferenceStore:
    return PreferenceStore(data_dir / "preferences.sqlite3")


async def seed(data_dir: Path, recorded: str | None) -> None:
    store = preferences(data_dir)
    for username, on in ON.items():
        await store.patch(username, {"suggestions": on, "task_board": True})
    if recorded is not None:
        await store.record_provider("suggestions", recorded)


async def switches(data_dir: Path, permission: str = "suggestions") -> dict[str, bool | None]:
    store = preferences(data_dir)
    return {username: getattr(await store.get(username), permission) for username in ON}


def start(data_dir: Path, name: str) -> None:
    """Start a gateway on ``data_dir`` under ``name``, and stop it again."""
    config = make_config(data_dir, provider_names=ProviderNames(suggestions=name))
    with TestClient(create_app(build_state(config))):
        pass


@pytest.mark.parametrize("model", ["small", ""])
@pytest.mark.parametrize(
    ("recorded", "current"),
    [("Old Co", "New Co"), (None, "Suggest Co"), ("", "Suggest Co"), ("Suggest Co", "")],
)
def test_a_new_provider_turns_every_accounts_suggestions_off(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    model: str,
    recorded: str | None,
    current: str,
) -> None:
    # Whether or not the gateway suggests anything now.
    monkeypatch.setenv("SUGGEST_MODEL", model)
    asyncio.run(seed(tmp_path, recorded))
    caplog.set_level(logging.INFO, logger="rc_gateway.suggestions")
    start(tmp_path, current)
    assert asyncio.run(switches(tmp_path)) == dict.fromkeys(ON, False)
    assert asyncio.run(switches(tmp_path, "task_board")) == dict.fromkeys(ON, True)
    assert asyncio.run(preferences(tmp_path).permitted_provider("suggestions")) == current
    [line] = [
        record
        for record in caplog.records
        if record.getMessage() == "suggested replies turned off for a new provider"
    ]
    assert line.fields == {"accounts": 2}  # type: ignore[attr-defined]


@pytest.mark.parametrize(("recorded", "current"), [("Suggest Co", "Suggest Co"), (None, "")])
def test_the_same_provider_keeps_every_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: str | None, current: str
) -> None:
    monkeypatch.setenv("SUGGEST_MODEL", "small")
    asyncio.run(seed(tmp_path, recorded))
    start(tmp_path, current)
    assert asyncio.run(switches(tmp_path)) == ON


def test_a_person_turns_it_on_again_under_the_new_name(tmp_path: Path) -> None:
    asyncio.run(seed(tmp_path, "Old Co"))
    config = make_config(tmp_path, provider_names=ProviderNames(suggestions="New Co"))
    with TestClient(create_app(build_state(config))) as client:
        auth = {"Authorization": f"Bearer {sign_in(client, 'admin', PASSWORD)}"}
        stored = client.get("/api/preferences", headers=auth).json()["preferences"]
        assert stored["suggestions"] is False
        client.patch("/api/preferences", json={"suggestions": True}, headers=auth)
    # The next start under the same name leaves that choice alone.
    start(tmp_path, "New Co")
    assert asyncio.run(switches(tmp_path)) == {"admin": True, "dana": False, "erin": False}
