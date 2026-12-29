"""Why an agent asks, in its own words: the `reason` of an approval (A73, PROTOCOL 5.7).

Every road an approval takes to the apps is driven here: Claude's own SDK callback and its channel's
relay, a Codex process of the device's own and the shared daemon, and Grok's requests.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from rc_client.events import MAX_REASON_CHARS, approval_reason
from rc_client.models import Session
from rc_client.registry import Registry
from rc_client.sessions.channel import SessionChannel
from tests import test_codex_daemon_sessions as daemon_tests
from tests import test_shared_control as shared_tests
from tests.helpers import event_validator
from tests.test_codex_approvals import build as codex_runner
from tests.test_grok_dialogs import desk as grok_desk
from tests.test_grok_runner import Recorder, wait_for

WHY = "Install the locked dependencies before running the test suite."

shared = shared_tests.harness
daemon = daemon_tests.harness


def conformant(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The cards, checked against the schema: the one that asks and the one that ends it."""
    validator = event_validator()
    for card in cards:
        validator.validate(card)
    return cards


# ------------------------------------------------------------------ the field


def test_a_reason_is_one_line() -> None:
    assert approval_reason("  Run the tests\n\n  twice\t", "pytest") == {
        "reason": "Run the tests twice"
    }


def test_a_long_reason_is_cut_with_an_ellipsis() -> None:
    [reason] = approval_reason("word " * 100, "pytest").values()
    assert len(reason) <= MAX_REASON_CHARS
    assert reason.endswith("word…")
    exact = "x" * MAX_REASON_CHARS
    assert approval_reason(exact, "pytest") == {"reason": exact}


@pytest.mark.parametrize("words", [None, "", " \n ", 7, ["Run the tests"], {"why": "tests"}])
def test_no_words_make_no_reason(words: Any) -> None:
    assert approval_reason(words, "pytest") == {}


def test_a_title_made_of_the_reason_is_not_said_twice() -> None:
    assert approval_reason("Reach the\nnetwork", "Reach the network") == {}


# --------------------------------------------------------------------- Claude


async def claude_asks(tmp_path: Path, tool: str, tool_input: dict[str, Any]) -> list[Any]:
    """What the apps are shown when Claude Code, run by the device, asks to use a tool."""
    from claude_agent_sdk import ToolPermissionContext

    from rc_client.agents.claude.adapter import ClaudeRunner

    registry = Registry(tmp_path / "state.sqlite3")
    session = Session(session_id="s1", device_id="d1", agent="claude", cwd=str(tmp_path))
    registry.upsert_session(session)
    recorder = Recorder()
    channel = SessionChannel(registry, session, recorder)
    runner = ClaudeRunner(channel, binary=None, cwd=str(tmp_path))
    asking = asyncio.create_task(
        runner._ask_approval(tool, tool_input, ToolPermissionContext(suggestions=[]))
    )
    await wait_for(lambda: bool(recorder.events("approval")))
    await runner.approve(recorder.events("approval")[0]["request_id"], "deny", None)
    await asking
    registry.close()
    return conformant(recorder.events("approval"))


async def test_claude_s_command_carries_the_description_the_model_wrote(tmp_path: Path) -> None:
    pending, resolved = await claude_asks(
        tmp_path, "Bash", {"command": "uv sync --frozen", "description": WHY}
    )
    assert (pending["title"], pending["reason"]) == ("uv sync --frozen", WHY)
    assert resolved["reason"] == WHY


@pytest.mark.parametrize(
    ("tool", "tool_input"),
    [
        ("Bash", {"command": "uv sync --frozen"}),
        ("Write", {"file_path": "/repo/a.txt", "content": "hi", "description": "not a reason"}),
        ("mcp__issues__create", {"title": "Flaky", "description": "The text of the issue"}),
    ],
)
async def test_nothing_else_of_claude_s_is_given_as_a_reason(
    tmp_path: Path, tool: str, tool_input: dict[str, Any]
) -> None:
    for card in await claude_asks(tmp_path, tool, tool_input):
        assert "reason" not in card


async def relayed(harness: shared_tests.Harness, **request: str) -> list[Any]:
    """What the apps are shown when a terminal's Claude Code asks, over its channel."""
    await harness.attach()
    await harness.hub.attach_permission_request(
        harness.attachment, {"request_id": "rttfm", **request}
    )
    asked = harness.events("approval")[-1]
    await harness.hub.approve(
        {"session_id": "sess-1", "request_id": asked["request_id"], "option_id": "allow"}
    )
    return conformant(harness.events("approval"))


async def test_a_relayed_command_carries_the_description_the_model_wrote(
    shared: shared_tests.Harness,
) -> None:
    pending, resolved = await relayed(
        shared,
        tool_name="Bash",
        description=WHY,
        input_preview='{"command": "uv sync --frozen", "description": "Install the lock…',
    )
    assert pending["reason"] == resolved["reason"] == WHY


@pytest.mark.parametrize(
    ("tool", "description"),
    [
        ("Write", "Write a file to the local filesystem."),
        # What Claude Code says itself when the model described nothing.
        ("Bash", "Run shell command"),
        ("Bash", ""),
    ],
)
async def test_the_relay_s_own_words_for_a_tool_are_no_reason(
    shared: shared_tests.Harness, tool: str, description: str
) -> None:
    cards = await relayed(
        shared, tool_name=tool, description=description, input_preview='{"command": "ls"}'
    )
    for card in cards:
        assert "reason" not in card


# ---------------------------------------------------------------------- Codex

COMMAND = "item/commandExecution/requestApproval"
FILE_CHANGE = "item/fileChange/requestApproval"
PERMISSIONS = "item/permissions/requestApproval"
OUTSIDE = "The command writes outside of the workspace."


async def codex_asks(tmp_path: Path, method: str, params: dict[str, Any]) -> list[Any]:
    """What the apps are shown when a Codex process of the device's own asks."""
    runner, recorder, registry = codex_runner(tmp_path)
    asking = asyncio.create_task(runner._on_request(method, params))
    await wait_for(lambda: bool(recorder.events("approval")))
    await runner.approve(recorder.events("approval")[0]["request_id"], "accept", None)
    await asking
    registry.close()
    return conformant(recorder.events("approval"))


async def daemon_asks(
    harness: daemon_tests.Harness, method: str, params: dict[str, Any]
) -> list[Any]:
    """What the apps are shown when the shared daemon asks."""
    await daemon_tests.started(harness, loaded=[daemon_tests.THREAD])
    await harness.daemon.ask(
        11, method, {"threadId": daemon_tests.THREAD, "turnId": "turn-1", "itemId": "i1", **params}
    )
    await daemon_tests.settle(lambda: harness.events("approval"))
    asked = harness.events("approval")[0]
    await harness.hub.approve(
        {
            "session_id": daemon_tests.THREAD,
            "request_id": asked["request_id"],
            "option_id": "allow",
        }
    )
    await daemon_tests.settle(lambda: len(harness.events("approval")) > 1)
    return conformant(harness.events("approval"))


@pytest.mark.parametrize(
    ("method", "params"),
    [(COMMAND, {"command": "touch /tmp/a.txt"}), (FILE_CHANGE, {"grantRoot": "/tmp"})],
)
async def test_codex_says_why_on_either_road(
    tmp_path: Path, daemon: daemon_tests.Harness, method: str, params: dict[str, Any]
) -> None:
    asked = {**params, "reason": OUTSIDE}
    own = await codex_asks(tmp_path / "own", method, asked)
    for card in [*own, *await daemon_asks(daemon, method, asked)]:
        assert card["reason"] == OUTSIDE
        assert card["title"] in params.values()


async def test_codex_without_a_reason_gives_none(
    tmp_path: Path, daemon: daemon_tests.Harness
) -> None:
    asked = {"command": "touch /tmp/a.txt", "reason": None}
    own = await codex_asks(tmp_path / "own", COMMAND, asked)
    for card in [*own, *await daemon_asks(daemon, COMMAND, asked)]:
        assert "reason" not in card


async def test_a_permission_is_titled_with_its_reason_and_says_it_once(
    tmp_path: Path, daemon: daemon_tests.Harness
) -> None:
    asked = {"reason": OUTSIDE, "permissions": {"network": {"enabled": True}}}
    own = await codex_asks(tmp_path / "own", PERMISSIONS, asked)
    for card in [*own, *await daemon_asks(daemon, PERMISSIONS, asked)]:
        assert card["title"] == OUTSIDE
        assert "reason" not in card


# ----------------------------------------------------------------------- Grok


def grok_call(name: str, raw: dict[str, Any], **more: Any) -> dict[str, Any]:
    """A call as Grok 1.0.52 puts it when it asks, with the tool named in `_meta`."""
    tool = {"version": 1, "name": name, "namespace": "grok_build", **more.pop("tool", {})}
    return {"toolCallId": "call-1", "rawInput": raw, "_meta": {"x.ai/tool": tool}, **more}


async def grok_asks(tmp_path: Path, call: dict[str, Any]) -> list[Any]:
    """What the apps are shown when Grok Build asks."""
    dialogs, channel, recorder = grok_desk(tmp_path)
    options = [
        {"optionId": "allow-once", "name": "Yes", "kind": "allow_once"},
        {"optionId": "reject-once", "name": "No", "kind": "reject_once"},
    ]
    request = {"sessionId": "s1", "toolCall": call, "options": options}
    asking = asyncio.create_task(dialogs.request("session/request_permission", request))
    await wait_for(lambda: bool(recorder.events("approval")))
    await dialogs.approve(recorder.events("approval")[0]["request_id"], "reject-once", None)
    await asking
    channel.registry.close()
    return conformant(recorder.events("approval"))


async def test_grok_s_command_carries_its_description_and_its_real_kind(tmp_path: Path) -> None:
    call = grok_call(
        "run_terminal_command",
        {"command": "uv sync --frozen", "description": WHY},
        title="Execute `uv sync --frozen`",
        kind="execute",
    )
    for card in await grok_asks(tmp_path, call):
        assert (card["tool"], card["tool_kind"]) == ("run_terminal_command", "shell")
        assert (card["title"], card["reason"]) == ("uv sync --frozen", WHY)


@pytest.mark.parametrize(
    ("call", "tool_kind", "title"),
    [
        (grok_call("read_file", {"target_file": "/etc/hosts"}, kind="read"), "read", "/etc/hosts"),
        (grok_call("search_replace", {"file_path": "/repo/a.py"}), "edit", "/repo/a.py"),
        (grok_call("web_search", {"query": "uv lockfile"}, kind="fetch"), "web", "uv lockfile"),
        # An older Grok names no tool: its title is the tool's bare name, or ACP's kind tells.
        ({"title": "write", "rawInput": {"path": "x.txt"}}, "write", "x.txt"),
        ({"title": "Delete `x.txt`", "kind": "delete"}, "edit", "Delete `x.txt`"),
        ({}, "other", "run a tool"),
    ],
)
async def test_grok_s_approval_has_the_kind_of_its_call(
    tmp_path: Path, call: dict[str, Any], tool_kind: str, title: str
) -> None:
    for card in await grok_asks(tmp_path, call):
        assert (card["tool_kind"], card["title"]) == (tool_kind, title)
        assert "reason" not in card


async def test_an_argument_of_an_mcp_tool_is_not_grok_s_reason(tmp_path: Path) -> None:
    call = grok_call(
        "create_issue",
        {"title": "Flaky sign-in", "description": "The text of the issue"},
        tool={"namespace": "issues"},
        title="create_issue",
    )
    for card in await grok_asks(tmp_path, call):
        assert card["tool_kind"] == "mcp"
        assert "reason" not in card
