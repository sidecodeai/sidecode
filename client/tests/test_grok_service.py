"""Joining a Grok session a terminal is running, through the machine's leader.

The service drives a real child process speaking real JSON-RPC
(`tests/fake_grok_agent.py` in one of its `leader` modes), so the spawn, the
framing, the replay and the fan-out of approvals are exercised end to end.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import urllib.parse
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from rc_client import attachments
from rc_client.agents.claude import transcripts as claude_transcripts
from rc_client.agents.codex import rollouts as codex_rollouts
from rc_client.agents.grok import adapter as grok_adapter
from rc_client.agents.grok import cursor as grok_cursor
from rc_client.agents.grok import dialogs as grok_dialogs
from rc_client.agents.grok import runtime as grok_runtime
from rc_client.agents.grok.adapter import GrokRunner
from rc_client.agents.grok.service import GrokLeaderService
from rc_client.config import MirrorConfig
from rc_client.errors import RcError
from rc_client.models import AgentInfo, Session
from rc_client.registry import Registry
from rc_client.sessions.hub import SessionEntry, SessionHub
from rc_client.sessions.mirror import MirrorService
from tests.test_grok_runner import Peer, Recorder, shim, wait_for

SESSION = "01a09b4f-1b25-7e92-b96b-356d292ff2d0"
CWD = "/Users/me/dev/gateway"
TOOL_CALL = "call-e5a20e6a-35fc-40c3-b31f-8d5114d01af4-0"
SHOT = {"name": "shot.png", "mime": "image/png", "data_base64": "aGVsbG8="}
SHOT_SHOWN = {"name": "shot.png", "mime": "image/png", "size": 5}
# The replay in `fixtures/grok/resume.jsonl` carries these counters.
PROMPT_INDEX = 4
REPLY_INDEX = 35


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "grok"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "config.toml").write_text("[cli]\nuse_leader = true\n", encoding="utf-8")
    monkeypatch.setattr(grok_runtime, "home", lambda: directory)
    monkeypatch.delenv("GROK_SANDBOX", raising=False)
    # A scan looks at all three agents; the other two belong to the developer.
    monkeypatch.setattr(claude_transcripts, "discover", lambda *args: [])
    monkeypatch.setattr(codex_rollouts, "discover", lambda *args: [])
    return directory


def register(home: Path, session_id: str = SESSION, pid: int | None = None) -> None:
    """Write Grok's own registry the way a running TUI writes it."""
    (home / "active_sessions.json").write_text(
        json.dumps(
            [
                {
                    "session_id": session_id,
                    "pid": os.getpid() if pid is None else pid,
                    "cwd": CWD,
                    "opened_at": 1789312055,
                }
            ]
        ),
        encoding="utf-8",
    )


def unregister(home: Path) -> None:
    (home / "active_sessions.json").write_text("[]", encoding="utf-8")


def write_summary(home: Path, title: str = "Uninstalling the Codex CLI") -> None:
    directory = home / "sessions" / urllib.parse.quote(CWD, safe="") / SESSION
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "summary.json").write_text(
        json.dumps({"info": {"id": SESSION, "cwd": CWD}, "generated_title": title}),
        encoding="utf-8",
    )


def leader_peer(
    tmp_path: Path, mode: str = "leader", loaded: list[str] | None = None, **extra: Any
) -> tuple[str, Peer]:
    binary, peer = shim(tmp_path, mode)
    settings: dict[str, Any] = {"loaded": SESSION if loaded is None else loaded, **extra}
    if isinstance(settings["loaded"], str):
        settings["loaded"] = [settings["loaded"]]
    (peer.directory / "leader.json").write_text(json.dumps(settings), encoding="utf-8")
    (peer.directory / "inject").mkdir(exist_ok=True)
    return binary, peer


def inject(peer: Peer, name: str, payload: dict[str, Any]) -> None:
    """Push a message the leader would have sent unasked."""
    (peer.directory / "inject" / name).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def permission_request(session_id: str = SESSION) -> dict[str, Any]:
    """A request whose options include the one that enables always-approve mode."""
    return {
        "jsonrpc": "2.0",
        "id": 7001,
        "method": "session/request_permission",
        "params": {
            "sessionId": session_id,
            "toolCall": {
                "toolCallId": TOOL_CALL,
                "title": "run_terminal_command",
                "kind": "execute",
                "rawInput": {"command": "rm scratch.txt"},
            },
            "options": [
                {"optionId": "allow-once", "name": "Yes", "kind": "allow_once"},
                {
                    "optionId": "enable-always-approve",
                    "name": "Yes, and don't ask again for anything",
                    "kind": "allow_once",
                },
                {"optionId": "reject-once", "name": "No", "kind": "reject_once"},
            ],
        },
    }


def notification(
    session_id: str, update: dict[str, Any], meta: dict[str, Any] | None = None
) -> Any:
    params: dict[str, Any] = {"sessionId": session_id, "update": update}
    if meta:
        params["_meta"] = meta
    return {"jsonrpc": "2.0", "method": "_x.ai/session_notification", "params": params}


def connected(service: GrokLeaderService) -> bool:
    """Whether the leader connection is up, read afresh each time it is asked."""
    return bool(service.ready)


def control_of(entry: SessionEntry) -> str:
    """Who owns the session right now, as a plain string a test can compare."""
    return str(entry.session.control)


def build(tmp_path: Path) -> tuple[SessionHub, Recorder, GrokLeaderService]:
    registry = Registry(tmp_path / "state.sqlite3")
    recorder = Recorder()
    info = AgentInfo(
        agent="grok",
        available=True,
        path="/unused",
        capabilities=["attachments"],
        shared_attachments=True,
    )
    hub = SessionHub(registry, recorder, "d1", lambda: [info])
    service = GrokLeaderService(hub)
    hub.grok_leader = service
    return hub, recorder, service


# ------------------------------------------------------------------ adoption


async def test_a_registered_leader_session_becomes_shared(home: Path, tmp_path: Path) -> None:
    write_summary(home)
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, _, service = build(tmp_path)
    await service.tick(binary)

    entry = hub.entries[SESSION]
    assert entry.session.origin == "terminal"
    assert entry.session.control == "shared"
    assert entry.session.cwd == CWD
    assert entry.session.title == "Uninstalling the Codex CLI"
    assert entry.holder_pid == os.getpid()
    assert service.knows(SESSION) is True
    assert isinstance(entry.runner, GrokRunner)
    assert entry.runner.attached is True
    assert peer.params("session/load")["sessionId"] == SESSION
    await service.stop()


async def test_a_terminal_outside_the_leader_stays_with_the_mirror(
    home: Path, tmp_path: Path
) -> None:
    """`use_leader` off or a sandbox profile: the leader never has the session."""
    register(home)
    binary, peer = leader_peer(tmp_path, loaded=[])
    hub, _, service = build(tmp_path)
    await service.tick(binary)

    assert service.knows(SESSION) is False
    assert SESSION not in hub.entries
    assert "session/load" not in peer.methods()
    await service.stop()


async def test_a_join_that_is_cut_off_is_made_again(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tick that takes too long is given up wherever it is, and this one had joined nothing."""
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, _, service = build(tmp_path)
    joining = asyncio.Event()

    async def never_answers(runner: GrokRunner) -> None:
        joining.set()
        await asyncio.Event().wait()

    with monkeypatch.context() as patch:
        patch.setattr(GrokRunner, "start", never_answers)
        tick = asyncio.create_task(service.tick(binary))
        await asyncio.wait_for(joining.wait(), timeout=10)
        tick.cancel()
        with pytest.raises(asyncio.CancelledError):
            await tick
    assert service.knows(SESSION) is False
    assert hub.entries[SESSION].runner is None

    await service.tick(binary)

    assert len(peer.calls("session/load")) == 1
    assert control_of(hub.entries[SESSION]) == "shared"
    await service.stop()


async def test_the_leader_is_left_alone_without_the_flag(home: Path, tmp_path: Path) -> None:
    (home / "config.toml").write_text("[cli]\nuse_leader = false\n", encoding="utf-8")
    register(home)
    binary, peer = leader_peer(tmp_path)
    _, _, service = build(tmp_path)
    await service.tick(binary)

    assert connected(service) is False
    assert peer.methods() == []
    await service.stop()


# ------------------------------------------------------------------- control


async def test_a_terminal_that_left_leaves_a_resumable_session(home: Path, tmp_path: Path) -> None:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    await service.tick(binary)
    assert hub.entries[SESSION].session.control == "shared"

    unregister(home)
    await service.tick(binary)
    entry = hub.entries[SESSION]
    assert entry.session.control == "none"
    # The leader still holds it, so the runner stays attached and a send resumes
    # the very same conversation.
    assert isinstance(entry.runner, GrokRunner)
    assert [event["control"] for event in recorder.events("meta") if "control" in event] == ["none"]
    assert "session/close" not in peer.methods()
    await service.stop()


async def test_a_device_turn_keeps_control_remote(home: Path, tmp_path: Path) -> None:
    register(home)
    binary, peer = leader_peer(tmp_path, mode="leader-cancel")
    hub, recorder, service = build(tmp_path)
    await service.tick(binary)
    entry = hub.entries[SESSION]
    unregister(home)

    assert isinstance(entry.runner, GrokRunner)
    await entry.runner.send("keep going")
    await wait_for(lambda: recorder.events("thinking"))
    await service.tick(binary)
    assert control_of(entry) == "remote"

    await entry.runner.interrupt()
    await wait_for(lambda: recorder.events("turn_completed"))
    await service.tick(binary)
    assert control_of(entry) == "none"
    assert "session/close" not in peer.methods()
    await service.stop()


async def test_a_registered_session_never_has_its_session_closed(
    home: Path, tmp_path: Path
) -> None:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, _, service = build(tmp_path)
    await service.tick(binary)
    entry = hub.entries[SESSION]
    assert entry.runner is not None
    await entry.runner.close()
    await service.stop()
    assert "session/close" not in peer.methods()


# ------------------------------------------------ A39: closing the session


async def test_closing_a_session_cancels_the_turn_and_unloads_it(
    home: Path, tmp_path: Path
) -> None:
    """The one place `session/close` is sent: a session no terminal is in (A39)."""
    register(home)
    binary, peer = leader_peer(tmp_path, mode="leader-cancel")
    hub, recorder, service = build(tmp_path)
    await service.tick(binary)
    entry = hub.entries[SESSION]
    unregister(home)
    assert isinstance(entry.runner, GrokRunner)
    await entry.runner.send("keep going")
    await wait_for(lambda: recorder.events("thinking"))
    await service.tick(binary)
    assert control_of(entry) == "remote"

    result = await hub.archive({"session_id": SESSION, "archived": True})

    assert "session/cancel" in peer.methods()
    assert peer.params("session/close")["sessionId"] == SESSION
    assert hub.entries[SESSION].runner is None
    session = result["session"]
    assert (session["archived"], session["control"], session["state"]) == (True, "none", "stopped")
    await service.stop()


async def test_closing_never_unloads_a_session_a_terminal_is_in(home: Path, tmp_path: Path) -> None:
    """`session/close` unloads for every client of the leader, the TUI included.

    Closing a session a terminal holds ends the TUI first (A61); where it cannot,
    nothing changes, and nothing is unloaded either.
    """
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, _, service = build(tmp_path)
    await service.tick(binary)
    entry = hub.entries[SESSION]
    assert control_of(entry) == "shared"

    with pytest.raises(RcError) as refused:
        await hub.archive({"session_id": SESSION, "archived": True})

    assert refused.value.code == "unsupported"
    assert "session/close" not in peer.methods()
    assert control_of(hub.entries[SESSION]) == "shared"
    assert hub.entries[SESSION].session.archived is False
    await service.stop()


# -------------------------------------------------------------------- replay


async def test_the_replay_is_published_only_above_the_mark_the_mirror_left(
    home: Path, tmp_path: Path
) -> None:
    register(home)
    binary, _ = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    # The mirror already tailed as far as the thinking block.
    grok_cursor.write(hub.registry, SESSION, PROMPT_INDEX)
    await service.tick(binary)
    await wait_for(lambda: recorder.events("assistant_text"))

    assert recorder.events("user_message") == []
    assert recorder.events("assistant_text")[-1]["text"] == "OK"
    assert grok_cursor.read(hub.registry, SESSION) >= REPLY_INDEX
    await service.stop()


async def test_the_whole_conversation_arrives_when_nothing_was_read_before(
    home: Path, tmp_path: Path
) -> None:
    register(home)
    binary, _ = leader_peer(tmp_path)
    _, recorder, service = build(tmp_path)
    await service.tick(binary)
    await wait_for(lambda: recorder.events("user_message"))

    assert recorder.events("user_message")[0]["source"] == "terminal"
    assert recorder.events("user_message")[0]["text"] == "Reply with exactly OK"
    await service.stop()


async def test_the_mirror_stands_down_for_a_session_the_leader_holds(
    home: Path, tmp_path: Path
) -> None:
    register(home)
    write_summary(home)
    directory = home / "sessions" / urllib.parse.quote(CWD, safe="") / SESSION
    (directory / "updates.jsonl").write_text(
        json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {}}) + "\n",
        encoding="utf-8",
    )
    binary, _ = leader_peer(tmp_path)
    hub, _, service = build(tmp_path)
    mirror = MirrorService(hub, MirrorConfig(), grok_leader=service)

    await service.tick(binary)
    await mirror.scan_once()
    await mirror.tail_once()
    assert service.knows(SESSION) is True
    assert SESSION not in mirror._grok
    # The mark the mirror keeps is the one the leader reads, so nothing doubles.
    assert grok_cursor.read(hub.registry, SESSION) > 0
    await service.stop()


# ------------------------------------------------------------------- prompts


async def test_the_device_s_own_prompt_is_not_echoed_back_as_a_second_bubble(
    home: Path, tmp_path: Path
) -> None:
    register(home)
    binary, _ = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)
    entry = hub.entries[SESSION]
    assert isinstance(entry.runner, GrokRunner)

    await entry.runner.send("Reply with exactly OK")
    await wait_for(lambda: recorder.events("turn_completed"))
    sent = [
        event
        for event in recorder.events("user_message")
        if event["text"] == "Reply with exactly OK"
    ]
    assert len(sent) == 1
    assert sent[0]["source"] == "remote"
    await service.stop()


async def test_a_message_queued_during_a_device_turn_follows_it_once(
    home: Path, tmp_path: Path
) -> None:
    """On the leader too the queue waits for the prompt's answer (A28, A43)."""
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)

    one, two = str(uuid.uuid4()), str(uuid.uuid4())
    first = await hub.send({"id": one, "session_id": SESSION, "text": "one"})
    second = await hub.send({"id": two, "session_id": SESSION, "text": "two"})
    assert (first["accepted"], second["accepted"]) == ("sent", "queued")

    await wait_for(lambda: len(recorder.events("turn_completed")) == 2, timeout=5)
    await asyncio.sleep(0.2)
    assert [call["prompt"][0]["text"] for call in peer.calls("session/prompt")] == ["one", "two"]
    bubbles = [(event["block_id"], event["text"]) for event in recorder.events("user_message")]
    assert bubbles == [(one, "one"), (two, "two")]
    assert len(recorder.events("turn_completed")) == 2
    assert hub.entries[SESSION].queue == []
    await service.stop()


async def test_a_prompt_typed_at_the_terminal_arrives_as_a_terminal_message(
    home: Path, tmp_path: Path
) -> None:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)

    inject(
        peer,
        "10-typed.json",
        notification(
            SESSION,
            {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": "hello"}},
            {"eventId": f"{SESSION}-1001", "promptId": "p-1"},
        ),
    )
    await wait_for(lambda: recorder.events("user_message"))
    typed = recorder.events("user_message")[0]
    assert typed["text"] == "hello"
    assert typed["source"] == "terminal"
    assert hub.entries[SESSION].session.turn is not None
    await service.stop()


async def test_a_prompt_with_files_is_echoed_back_as_one_bubble_without_paths(
    home: Path, tmp_path: Path
) -> None:
    """A49: the leader echoes the prompt as sent, paths and all, and it is ours."""
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)
    assert hub.entries[SESSION].session.control == "shared"

    result = await hub.send(
        {"id": "req-1", "session_id": SESSION, "text": "look", "attachments": [SHOT]}
    )
    await wait_for(lambda: recorder.events("turn_completed"))

    assert result == {"accepted": "sent"}
    [folder] = (attachments.state_root() / SESSION).iterdir()
    prompt = peer.params("session/prompt")["prompt"][0]["text"]
    assert prompt == f"look\n\nAttached files:\n- shot.png: {folder / 'shot.png'}"
    [bubble] = recorder.events("user_message")
    assert (bubble["text"], bubble["source"]) == ("look", "remote")
    assert bubble["attachments"] == [SHOT_SHOWN]
    assert str(attachments.state_root()) not in json.dumps(recorder.frames)
    await service.stop()


async def test_a_prompt_with_files_from_elsewhere_is_shown_without_its_paths(
    home: Path, tmp_path: Path
) -> None:
    """One the leader replays or another client sent: the words and the names only."""
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)
    written = attachments.materialise(SESSION, [SHOT])

    inject(
        peer,
        "10-attached.json",
        notification(
            SESSION,
            {
                "sessionUpdate": "user_message_chunk",
                "content": {"type": "text", "text": attachments.describe("look", written)},
            },
            {"eventId": f"{SESSION}-1001", "promptId": "p-1"},
        ),
    )
    await wait_for(lambda: recorder.events("user_message"))
    [bubble] = recorder.events("user_message")
    assert (bubble["text"], bubble["source"]) == ("look", "terminal")
    assert bubble["attachments"] == [SHOT_SHOWN]
    assert str(attachments.state_root()) not in json.dumps(recorder.frames)
    await service.stop()


# ----------------------------------------------------------------- approvals


async def test_the_always_approve_option_is_never_offered(home: Path, tmp_path: Path) -> None:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)

    inject(peer, "10-permission.json", permission_request())
    await wait_for(lambda: recorder.events("approval"))
    pending = recorder.events("approval")[0]
    assert [option["id"] for option in pending["options"]] == ["allow-once", "reject-once"]
    assert pending["title"] == "rm scratch.txt"
    await service.stop()


async def test_an_approval_answered_elsewhere_ends_as_elsewhere(home: Path, tmp_path: Path) -> None:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)

    inject(peer, "10-permission.json", permission_request())
    await wait_for(lambda: recorder.events("approval"))
    inject(
        peer,
        "20-resolved.json",
        notification(SESSION, {"sessionUpdate": "interaction_resolved", "tool_call_id": TOOL_CALL}),
    )
    await wait_for(lambda: len(recorder.events("approval")) > 1)
    resolved = recorder.events("approval")[-1]
    assert resolved["status"] == "resolved"
    assert resolved["decision"] == {"option_id": "elsewhere", "by": "terminal"}
    answers = [message for message in peer.requests() if message.get("method") is None]
    assert answers[-1]["result"] == {"outcome": {"outcome": "cancelled"}}
    await service.stop()


async def test_a_shared_approval_waits_for_the_terminal_with_no_deadline_of_its_own(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Any reply would settle the TUI's dialog too, so on a shared session nothing times it out."""
    monkeypatch.setattr(grok_dialogs, "APPROVAL_TIMEOUT", 0.2)
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)

    inject(peer, "10-permission.json", permission_request())
    await wait_for(lambda: recorder.events("approval"))
    await asyncio.sleep(0.6)
    assert [event["status"] for event in recorder.events("approval")] == ["pending"]
    inject(
        peer,
        "20-resolved.json",
        notification(SESSION, {"sessionUpdate": "interaction_resolved", "tool_call_id": TOOL_CALL}),
    )
    await wait_for(lambda: len(recorder.events("approval")) > 1)
    assert recorder.events("approval")[-1]["decision"] == {
        "option_id": "elsewhere",
        "by": "terminal",
    }
    await service.stop()


# ----------------------------------------------------------------- questions

QUESTION_ROWS = Path(__file__).resolve().parent / "fixtures" / "grok" / "question.jsonl"
ENDINGS = Path(__file__).resolve().parent / "fixtures" / "grok" / "question-endings.json"
QUESTION_CALL = "call-fc45441f-1692-4d2b-b8c9-8ef58e676624-1"


def ask_in_terminal(peer: Peer, step: str, request_id: int = 7002) -> None:
    """Grok asking a question on the leader, as recorded: the request comes last."""
    rows = [json.loads(line) for line in QUESTION_ROWS.read_text(encoding="utf-8").splitlines()]
    rows[-1] = {**rows[-1], "id": request_id}
    for index, row in enumerate(rows):
        inject(peer, f"{step}-{index}.json", row)


def ask_again(peer: Peer, step: str, request_id: int) -> None:
    """The leader asking an open question again, as it does whoever joins: the request alone."""
    rows = [json.loads(line) for line in QUESTION_ROWS.read_text(encoding="utf-8").splitlines()]
    inject(peer, f"{step}.json", {**rows[-1], "id": request_id})


def settle_elsewhere(peer: Peer, step: str, ending: str) -> None:
    """Another client settled the question: `interaction_resolved`, then the tool's result."""
    update = dict(json.loads(ENDINGS.read_text(encoding="utf-8"))[ending]["result"])
    update["toolCallId"] = QUESTION_CALL
    resolved = {"sessionUpdate": "interaction_resolved", "tool_call_id": QUESTION_CALL}
    inject(peer, f"{step}-0.json", notification(SESSION, resolved))
    inject(
        peer,
        f"{step}-1.json",
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {"sessionId": SESSION, "update": update},
        },
    )


PROBES = itertools.count(7900)


async def settled(peer: Peer) -> None:
    """Every message injected so far has been handled: the device refused one sent after them.

    A request for a session nothing here holds, and not a prompt, is answered at
    once with an error; replies leave in the order the requests came.
    """
    probe_id = next(PROBES)
    probe = {
        "jsonrpc": "2.0",
        "id": probe_id,
        "method": "fs/read_text_file",
        "params": {"sessionId": "other"},
    }
    inject(peer, f"99-probe-{probe_id}.json", probe)
    await wait_for(lambda: peer.reply(probe_id) is not None)
    await asyncio.sleep(0.05)


async def shared_session(
    home: Path, tmp_path: Path
) -> tuple[SessionHub, Recorder, GrokLeaderService, Peer]:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)
    assert hub.entries[SESSION].session.control == "shared"
    return hub, recorder, service, peer


def statuses(recorder: Recorder) -> list[str]:
    return [str(event["status"]) for event in recorder.events("question")]


async def test_a_terminal_session_s_question_is_answered_from_an_app(
    home: Path, tmp_path: Path
) -> None:
    hub, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10")
    await wait_for(lambda: statuses(recorder) == ["pending"])
    pending = recorder.events("question")[0]
    assert hub.entries[SESSION].session.state == "needs_input"

    answers = {"q0": ["o0"]}
    params = {"session_id": SESSION, "request_id": pending["request_id"], "answers": answers}
    assert await hub.answer(params) == {}
    await wait_for(lambda: peer.reply(7002) is not None)
    reply = peer.reply(7002)
    assert reply is not None
    assert reply["result"] == {
        "outcome": "accepted",
        "answers": {"Which color should I use?": "Red"},
    }
    resolved = recorder.events("question")[-1]
    assert (resolved["status"], resolved["by"], resolved["answers"]) == (
        "resolved",
        "remote",
        answers,
    )
    assert hub.entries[SESSION].session.state == "running"
    await service.stop()


async def test_a_question_the_terminal_answered_shows_its_answer_and_gets_no_reply(
    home: Path, tmp_path: Path
) -> None:
    """The regression: a reply of the device's own would have settled it for the TUI."""
    _, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10")
    await wait_for(lambda: statuses(recorder) == ["pending"])
    settle_elsewhere(peer, "20", "answered")

    await wait_for(lambda: statuses(recorder) == ["pending", "resolved"])
    resolved = recorder.events("question")[-1]
    assert resolved["by"] == "terminal"
    assert resolved["answers"] == {"q0": ["o1"]}
    await settled(peer)
    assert peer.reply(7002) is None
    await service.stop()


async def test_free_text_typed_at_the_terminal_leaves_the_answers_out(
    home: Path, tmp_path: Path
) -> None:
    _, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10")
    await wait_for(lambda: statuses(recorder) == ["pending"])
    settle_elsewhere(peer, "20", "free_text")

    await wait_for(lambda: statuses(recorder) == ["pending", "resolved"])
    resolved = recorder.events("question")[-1]
    assert resolved["by"] == "terminal"
    assert "answers" not in resolved
    await service.stop()


async def test_a_question_nobody_answered_expires(home: Path, tmp_path: Path) -> None:
    hub, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10")
    await wait_for(lambda: statuses(recorder) == ["pending"])
    settle_elsewhere(peer, "20", "timed_out")

    await wait_for(lambda: statuses(recorder) == ["pending", "expired"])
    await settled(peer)
    assert peer.reply(7002) is None
    await wait_for(lambda: hub.entries[SESSION].session.state == "running", timeout=5)
    await service.stop()


async def test_a_question_asked_again_after_a_rejoin_keeps_its_one_card(
    home: Path, tmp_path: Path
) -> None:
    """The leader asks again whoever joins while a question is open (A52)."""
    hub, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10", request_id=7002)
    await wait_for(lambda: statuses(recorder) == ["pending"])
    ask_again(peer, "20", request_id=7003)
    await settled(peer)
    assert statuses(recorder) == ["pending"]

    pending = recorder.events("question")[0]
    params = {"session_id": SESSION, "request_id": pending["request_id"], "answers": {"q0": ["o1"]}}
    assert await hub.answer(params) == {}
    await wait_for(lambda: peer.reply(7003) is not None)
    reply = peer.reply(7003)
    assert reply is not None
    assert reply["result"]["answers"] == {"Which color should I use?": "Blue"}
    await settled(peer)
    assert peer.reply(7002) is None, "the request it replaced is never answered"
    await wait_for(lambda: statuses(recorder) == ["pending", "resolved"], timeout=5)
    await service.stop()


async def test_a_question_asked_again_then_answered_elsewhere_ends_once(
    home: Path, tmp_path: Path
) -> None:
    _, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10", request_id=7002)
    await wait_for(lambda: statuses(recorder) == ["pending"])
    ask_again(peer, "20", request_id=7003)
    settle_elsewhere(peer, "30", "answered")

    await wait_for(lambda: statuses(recorder) == ["pending", "resolved"])
    assert recorder.events("question")[-1]["by"] == "terminal"
    await settled(peer)
    assert peer.reply(7002) is None
    assert peer.reply(7003) is None
    assert statuses(recorder) == ["pending", "resolved"]
    await service.stop()


async def test_the_permission_check_before_a_question_does_not_end_it(
    home: Path, tmp_path: Path
) -> None:
    """The check and the question share one tool call id; only the question's own ending counts."""
    hub, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10")
    await wait_for(lambda: statuses(recorder) == ["pending"])
    check = {"sessionUpdate": "interaction_resolved", "tool_call_id": QUESTION_CALL}
    inject(peer, "20-check.json", notification(SESSION, check))
    await settled(peer)
    assert statuses(recorder) == ["pending"]

    pending = recorder.events("question")[0]
    params = {"session_id": SESSION, "request_id": pending["request_id"], "answers": {"q0": ["o0"]}}
    assert await hub.answer(params) == {}
    await wait_for(lambda: peer.reply(7002) is not None)
    await service.stop()


async def test_the_end_of_the_turn_ends_what_it_asked(home: Path, tmp_path: Path) -> None:
    """A question or an approval still open when the turn ends expires, unanswered."""
    hub, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10")
    inject(peer, "20-permission.json", permission_request())
    await wait_for(lambda: statuses(recorder) == ["pending"] and recorder.events("approval"))

    over = {"sessionUpdate": "turn_completed", "stop_reason": "cancelled", "elapsed_ms": 900}
    inject(peer, "30-over.json", notification(SESSION, over))
    await wait_for(lambda: statuses(recorder) == ["pending", "expired"])
    await wait_for(lambda: recorder.events("approval")[-1]["status"] == "expired")
    # A result that arrives after the turn is over changes nothing, the state least of all.
    settle_elsewhere(peer, "40", "answered")
    await settled(peer)
    assert statuses(recorder) == ["pending", "expired"]
    assert peer.reply(7002) is None
    assert peer.reply(7001) is None
    assert hub.entries[SESSION].session.state == "idle"
    await service.stop()


async def test_a_turn_ending_again_later_leaves_the_next_turn_alone(
    home: Path, tmp_path: Path
) -> None:
    """The same `turn_completed` again after the next turn asked: its prompt id says it is old."""
    hub, recorder, service, peer = await shared_session(home, tmp_path)
    over = {"sessionUpdate": "turn_completed", "prompt_id": "p-old", "stop_reason": "end_turn"}
    inject(peer, "10-over.json", notification(SESSION, over))
    await settled(peer)
    ask_in_terminal(peer, "20")
    await wait_for(lambda: statuses(recorder) == ["pending"])
    inject(peer, "30-over-again.json", notification(SESSION, over))
    await settled(peer)
    await asyncio.sleep(0.2)
    assert statuses(recorder) == ["pending"]
    assert hub.entries[SESSION].session.state == "needs_input"
    await service.stop()


@dataclass
class Stuck:
    """A session on a leader that never settles a cancelled prompt, at work on the first one."""

    hub: SessionHub
    recorder: Recorder
    service: GrokLeaderService
    peer: Peer

    @property
    def runner(self) -> GrokRunner:
        runner = self.hub.entries[SESSION].runner
        assert isinstance(runner, GrokRunner)
        return runner

    async def send(self, text: str, mode: str = "auto") -> str:
        frame = {"id": text, "session_id": SESSION, "text": text, "mode": mode}
        accepted: str = (await self.hub.send(frame))["accepted"]
        return accepted

    def prompts(self) -> list[dict[str, Any]]:
        return [each for each in self.peer.requests() if each.get("method") == "session/prompt"]

    def read(self) -> list[str]:
        return [each["params"]["prompt"][0]["text"] for each in self.prompts()]

    def ended(self) -> list[str]:
        return [each["stop_reason"] for each in self.recorder.events("turn_completed")]


@pytest.fixture
async def stuck(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Stuck]:
    monkeypatch.setattr(grok_adapter, "DRAIN_TIMEOUT", 0.3)
    register(home)
    binary, peer = leader_peer(tmp_path, mode="leader-stuck")
    hub, recorder, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)
    at = Stuck(hub, recorder, service, peer)
    assert await at.send("keep going") == "sent"
    await wait_for(lambda: recorder.events("thinking"))
    yield at
    await service.stop()


async def test_what_is_sent_with_a_stop_grok_does_not_heed_reaches_it(stuck: Stuck) -> None:
    """Grok may never answer the prompt it was to leave, and the session is through with it."""
    assert await stuck.send("do this instead", "interrupt") == "sent"
    await wait_for(lambda: stuck.read() == ["keep going", "do this instead"])
    assert stuck.hub.entries[SESSION].queue == []


async def test_the_queue_goes_on_after_a_stop_grok_does_not_heed(stuck: Stuck) -> None:
    assert await stuck.send("and then this", "queue") == "queued"
    assert await stuck.runner.interrupt() is True
    await wait_for(lambda: stuck.read() == ["keep going", "and then this"])


@pytest.mark.parametrize(
    "answer",
    [
        {"result": {"stopReason": "cancelled"}},
        {"error": {"code": -32603, "message": "the first prompt failed"}},
    ],
    ids=["settled", "failed"],
)
async def test_the_late_answer_of_a_prompt_that_was_given_up_ends_nothing(
    stuck: Stuck, answer: dict[str, Any]
) -> None:
    await stuck.send("do this instead", "interrupt")
    await wait_for(lambda: len(stuck.prompts()) == 2)
    late = {"jsonrpc": "2.0", "id": stuck.prompts()[0]["id"], **answer}
    inject(stuck.peer, "10-late.json", late)
    await wait_for(lambda: not stuck.runner._given_up)
    await asyncio.sleep(0.1)
    assert stuck.ended() == ["interrupted"] and stuck.runner.busy
    assert stuck.recorder.events("error") == []


async def test_a_close_waits_for_no_prompt_that_was_given_up(stuck: Stuck) -> None:
    await stuck.send("do this instead", "interrupt")
    waiting = list(stuck.runner._given_up)
    await stuck.runner.close()
    await wait_for(lambda: all(prompt.done() for prompt in waiting))
    assert [prompt.cancelled() for prompt in waiting] == [True]


async def test_two_stops_grok_does_not_heed_end_one_turn(stuck: Stuck) -> None:
    first = asyncio.create_task(stuck.runner.interrupt())
    await asyncio.sleep(0.1)
    second = asyncio.create_task(stuck.runner.interrupt())
    await first
    assert await stuck.send("and now this") == "sent"
    await second
    await asyncio.sleep(0.1)
    assert stuck.ended() == ["interrupted"] and stuck.runner.busy


async def test_a_turn_the_device_gave_up_on_ends_once(stuck: Stuck) -> None:
    """A cancel the leader never settles: the device ends its turn itself, and the leader's own
    ending of that turn, arriving after the next turn asked, ends nothing."""
    recorder, peer = stuck.recorder, stuck.peer
    assert await stuck.runner.interrupt() is True
    assert stuck.ended() == ["interrupted"]

    ask_in_terminal(peer, "10")
    await wait_for(lambda: statuses(recorder) == ["pending"])
    over = {"sessionUpdate": "turn_completed", "prompt_id": "prompt-1", "stop_reason": "cancelled"}
    inject(peer, "20-over.json", notification(SESSION, over))
    await settled(peer)
    await asyncio.sleep(0.2)
    assert statuses(recorder) == ["pending"]
    assert stuck.hub.entries[SESSION].session.state == "needs_input"


async def test_prompts_for_a_session_nobody_here_holds_get_no_reply(
    home: Path, tmp_path: Path
) -> None:
    """Any reply would settle the prompt for the terminal that is in that session."""
    binary, peer = leader_peer(tmp_path, loaded=[])
    _, recorder, service = build(tmp_path)
    assert await service.ensure(binary) is True

    ask_in_terminal(peer, "10", request_id=7002)
    inject(peer, "20-permission.json", permission_request())
    await settled(peer)
    assert peer.reply(7002) is None
    assert peer.reply(7001) is None
    assert recorder.events("question") == []
    assert recorder.events("approval") == []
    await service.stop()


async def test_a_prompt_the_device_cannot_answer_is_left_to_the_terminal(
    home: Path, tmp_path: Path
) -> None:
    _, _, service, peer = await shared_session(home, tmp_path)
    plan = {
        "jsonrpc": "2.0",
        "id": 7004,
        "method": "_x.ai/exit_plan_mode",
        "params": {"sessionId": SESSION, "toolCallId": "call-plan", "planContent": "1. Do it"},
    }
    inject(peer, "10-plan.json", plan)
    await settled(peer)
    assert peer.reply(7004) is None
    await service.stop()


async def test_letting_go_of_a_shared_session_leaves_its_prompts_to_the_terminal(
    home: Path, tmp_path: Path
) -> None:
    hub, recorder, service, peer = await shared_session(home, tmp_path)
    ask_in_terminal(peer, "10")
    inject(peer, "20-permission.json", permission_request())
    await wait_for(lambda: statuses(recorder) == ["pending"] and recorder.events("approval"))

    runner = hub.entries[SESSION].runner
    assert isinstance(runner, GrokRunner)
    await runner.close()
    await wait_for(lambda: statuses(recorder) == ["pending", "expired"])
    await wait_for(lambda: recorder.events("approval")[-1]["status"] == "expired")
    await settled(peer)
    assert peer.reply(7002) is None
    assert peer.reply(7001) is None
    await service.stop()


async def test_closing_a_session_only_the_device_is_in_still_refuses_its_prompts(
    home: Path, tmp_path: Path
) -> None:
    binary, peer = leader_peer(tmp_path, loaded=[], newSessionId=SESSION)
    hub, recorder, service = build(tmp_path)
    session = Session(
        session_id="temp-1", device_id="d1", agent="grok", cwd=str(tmp_path), origin="remote"
    )
    entry = hub.register_mirrored(session)
    assert await service.ensure(binary) is True
    runner = service.runner_for(entry, resume=None)
    await runner.start()
    entry.runner = runner
    await service.publish_control(entry)
    assert entry.session.control != "shared"

    ask_in_terminal(peer, "10")
    inject(peer, "20-permission.json", permission_request())
    await wait_for(lambda: statuses(recorder) == ["pending"] and recorder.events("approval"))
    await runner.close()
    await wait_for(lambda: peer.reply(7002) is not None and peer.reply(7001) is not None)
    question_reply, approval_reply = peer.reply(7002), peer.reply(7001)
    assert question_reply is not None and question_reply["result"] == {"outcome": "cancelled"}
    assert approval_reply is not None
    assert approval_reply["result"] == {"outcome": {"outcome": "cancelled"}}
    await service.stop()


# ------------------------------------------------------------------- titles


async def test_the_leader_s_index_names_a_session_with_no_summary(
    home: Path, tmp_path: Path
) -> None:
    register(home)
    binary, _ = leader_peer(tmp_path, titles={SESSION: "Porting the installer"})
    hub, _, service = build(tmp_path)
    await service.tick(binary)

    assert hub.entries[SESSION].session.title == "Porting the installer"
    await service.stop()


async def test_the_leader_s_own_title_reaches_the_apps(home: Path, tmp_path: Path) -> None:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, _, service = build(tmp_path)
    grok_cursor.write(hub.registry, SESSION, 999)
    await service.tick(binary)

    inject(
        peer,
        "10-changed.json",
        {
            "jsonrpc": "2.0",
            "method": "_x.ai/sessions/changed",
            "params": {
                "upserted": [{"sessionId": SESSION, "title": "Rewriting the installer"}],
                "removed": [],
            },
        },
    )
    await wait_for(lambda: hub.entries[SESSION].session.title == "Rewriting the installer")
    await service.stop()


# ------------------------------------------------------------------ the link


async def test_a_leader_that_died_is_rejoined_on_the_next_scan(home: Path, tmp_path: Path) -> None:
    register(home)
    binary, peer = leader_peer(tmp_path)
    hub, _, service = build(tmp_path)
    await service.tick(binary)
    assert connected(service) is True
    loads = len(peer.calls("session/load"))

    client = service._client
    assert client is not None
    agent = client._agent
    assert agent is not None
    child = agent._process
    assert child is not None
    child.kill()
    await wait_for(lambda: not connected(service), timeout=5)

    await service.tick(binary)
    assert connected(service) is True
    assert len(peer.calls("session/load")) > loads
    assert hub.entries[SESSION].session.control == "shared"
    await service.stop()


# ---------------------------------------------------------- device sessions


async def test_a_session_the_device_creates_runs_on_the_same_leader(
    home: Path, tmp_path: Path
) -> None:
    binary, peer = leader_peer(tmp_path, loaded=[], newSessionId=SESSION)
    hub, _, service = build(tmp_path)
    session = Session(
        session_id="temp-1", device_id="d1", agent="grok", cwd=str(tmp_path), origin="remote"
    )
    entry = hub.register_mirrored(session)
    assert await service.ensure(binary) is True

    runner = service.runner_for(entry, resume=None)
    await runner.start()
    entry.runner = runner
    await service.publish_control(entry)

    assert runner.attached is True
    assert peer.params("session/new")["cwd"] == str(tmp_path)
    assert hub.entries[SESSION].session.control == "remote"
    await runner.close()
    await service.stop()
