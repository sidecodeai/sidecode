"""A dialog can wait for the person while no turn runs, and nothing is typed into it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from rc_client.errors import RcError
from rc_client.sessions import typist
from tests.test_typist import Harness
from tests.test_typist_in_turn import BoxTerminal

ASKED = {
    "request_id": "abcde",
    "tool_name": "Bash",
    "description": "Run it",
    "input_preview": "{}",
}


@pytest.fixture
async def harness(tmp_path: Any) -> Any:
    built = Harness(tmp_path)
    built.attachment.claude_version = "2.1.358"
    yield built
    built.close()


async def asking(harness: Harness) -> tuple[Any, BoxTerminal]:
    """A sub-agent in the background asks for an approval, and the main turn is over."""
    terminal = BoxTerminal(in_turn=False, dialog=True)
    entry = await harness.attach(terminal)
    await harness.hub.shared.permission_request(entry, ASKED)
    state = entry.shared
    assert state is not None and (state.busy, state.injectable) == (False, True)
    return entry, terminal


async def not_drawn() -> None:
    raise AssertionError("a command that was not typed is drawn")


@pytest.mark.parametrize(
    "script",
    [
        lambda script: script.command("/compact", not_drawn),
        lambda script: script.rename("New name"),
        lambda script: script.set_effort("max"),
        lambda script: script.set_model("opus"),
    ],
    ids=["command", "rename", "effort", "model"],
)
@pytest.mark.parametrize("version", ["2.1.358", "2.1.338"])
async def test_what_an_app_asks_for_waits_until_the_dialog_is_answered(
    harness: Harness, version: str, script: Callable[[typist.Typist], Awaitable[Any]]
) -> None:
    harness.attachment.claude_version = version
    entry, terminal = await asking(harness)

    with pytest.raises(RcError) as caught:
        await script(typist.Typist(entry, terminal, harness.hub.shared))

    assert (caught.value.code, caught.value.message) == ("conflict", typist.ANSWER_FIRST)
    assert terminal.typed == []
    assert entry.shared.typed is None


async def test_closing_the_session_does_not_answer_the_dialog(harness: Harness) -> None:
    entry, terminal = await asking(harness)

    assert await typist.Typist(entry, terminal, harness.hub.shared).exit() is False
    assert terminal.typed == []
