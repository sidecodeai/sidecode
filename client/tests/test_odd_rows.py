"""A row of an agent's file that is JSON of another shape costs itself, and nothing beside it."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from rc_client import jsontext, tailing
from rc_client.agents.claude import past as claude_past
from rc_client.agents.claude import transcripts
from rc_client.agents.codex import past as codex_past
from rc_client.agents.codex import runtime as codex_runtime
from rc_client.agents.codex.daemon import past as codex_daemon
from rc_client.agents.grok import past as grok_past
from rc_client.agents.odd_rows import spared
from rc_client.agents.past import PastQuery
from rc_client.agents.pi import past as pi_past
from tests import test_past_codex, test_past_grok, test_past_pi
from tests.past_helpers import JUNE, Device, assistant, iso, text, transcript, user, written

ODD: list[Any] = [None, [], {}, "", "x", 7, True, float("inf"), [None], [1], ["x"], {"type": None}]
CALL = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}
RESULT = {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "a"}]}
QUEUED = {"type": "queued_command", "prompt": [{"type": "text", "text": "Meanwhile"}]}

CLAUDE = [
    {"type": "ai-title", "aiTitle": "A title"},
    user("Start"),
    {"type": "attachment", "attachment": QUEUED},
    assistant(CALL, JUNE + 1, "m1"),
    {"type": "user", "uuid": "u2", "message": {"role": "user", "content": [RESULT]}},
    {"type": "system", "subtype": "local_command", "content": "<command-name>/cost</command-name>"},
    assistant(text("Last"), JUNE + 2, "m2"),
]
COMMAND = {"type": "commandExecution", "id": "c1", "command": "ls", "cwd": "/w", "exitCode": 0}
CODEX = [
    {"type": "event_msg", "timestamp": iso(JUNE), "payload": {"type": kind, **fields}}
    for kind, fields in (
        ("task_started", {}),
        ("item_started", {"item": COMMAND}),
        ("item_completed", {"item": {**COMMAND, "aggregatedOutput": "a", "durationMs": 5}}),
        ("plan_update", {"plan": [{"step": "Look", "status": "pending"}]}),
    )
] + [test_past_codex.spoken("m2", "AgentMessage", "Text", "Last", JUNE)]
RAN = [{"type": "content", "content": {"type": "text", "text": "a"}}]
GROK = [
    test_past_grok.chunk(1, JUNE, "user_message_chunk", "Start"),
    test_past_grok.update(2, JUNE, "tool_call", toolCallId="t", title="ls", rawInput={"a": "b"}),
    test_past_grok.update(
        3, JUNE, "tool_call_update", toolCallId="t", status="completed", content=RAN
    ),
    test_past_grok.chunk(4, JUNE, "agent_message_chunk", "Last"),
]
ASKED = {"type": "toolCall", "id": "c", "name": "bash", "arguments": {"command": "ls"}}
GAVE = {"role": "toolResult", "toolCallId": "c", "toolName": "bash", "isError": False}
PI = [
    test_past_pi.message("Start"),
    *(
        {"type": "message", "id": f"a{number}", "parentId": f"a{number - 1}", "message": said}
        for number, said in (
            (2, {"role": "assistant", "content": [ASKED], "timestamp": JUNE}),
            (3, {**GAVE, "content": [{"type": "text", "text": "a"}], "timestamp": JUNE}),
            (4, {"role": "assistant", "content": [text("Last")], "timestamp": JUNE}),
        )
    ),
]


def places(value: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    if at:
        yield at
    if isinstance(value, dict | list):
        for key, inner in value.items() if isinstance(value, dict) else enumerate(value):
            yield from places(inner, (*at, key))


def broken(rows: list[dict[str, Any]]) -> Iterator[tuple[int, str, list[dict[str, Any]]]]:
    """The rows with each value in them, one at a time, replaced by each of the odd ones."""
    for number, row in enumerate(rows):
        for place in places(row):
            for odd in ODD:
                changed = copy.deepcopy(row)
                holder: Any = changed
                for key in place[:-1]:
                    holder = holder[key]
                holder[place[-1]] = odd
                yield number, str(place[-1]), [*rows[:number], changed, *rows[number + 1 :]]


def replaced(path: Path, rows: list[dict[str, Any]], at: int) -> None:
    path.unlink(missing_ok=True)
    written(path, rows, at)


@pytest.mark.parametrize("agent", ["claude", "codex", "grok", "pi"])
def test_whatever_a_row_holds_the_others_are_read(agent: str) -> None:
    module: Any
    if agent == "claude":
        module, session_id, rows = claude_past, "s1", CLAUDE
        path = transcript("s1", [])
        rows = [{"sessionId": "s1", "cwd": "/w", "gitBranch": "main", **row} for row in rows]
        first: list[dict[str, Any]] = []
    elif agent == "codex":
        module, session_id, rows = codex_past, "t1", CODEX
        path = test_past_codex.rollout(codex_runtime.CODEX_HOME, "t1", "Start", JUNE)
        first = [json.loads(line) for line in path.read_text().splitlines()]
    elif agent == "grok":
        module, session_id, rows = grok_past, "g1", GROK
        test_past_grok.session("g1", [], generated_title="A title")
        path = test_past_grok.folder("g1") / "updates.jsonl"
        first = []
    else:
        module, session_id, rows = pi_past, "p1", PI
        path = test_past_pi.session("p1", [])
        first = [json.loads(path.read_text())]
    page_of = module.FILES.page
    opening = getattr(module, "_open_file", None) or module.open_session
    for number, (at, key, changed) in enumerate(broken(rows)):
        replaced(path, [*first, *changed], JUNE + number)
        page_of(module._files(), PastQuery(limit=5))
        opened = opening(session_id)
        assert opened is not None or agent in ("claude", "pi")
        if opened is None or at == len(rows) - 1 or key in ("id", "parentId", "isSidechain"):
            continue
        said = [event.fields.get("text") for event in opened.events]
        assert "Last" in said, (at, key, changed[at])


def test_an_odd_row_of_the_codex_daemon_s_list_costs_no_more_than_itself() -> None:
    row = {"id": "t1", "cwd": "/w", "createdAt": 1, "updatedAt": 2, "preview": "Hi"}
    for _, _, [changed] in broken([{**row, "source": "cli", "status": {"type": "idle"}}]):
        codex_daemon._used_at(changed)
        codex_daemon._past(changed)


async def test_a_file_that_cannot_be_described_is_left_out_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    transcript("good", [user("Good")], at=JUNE)
    transcript("odd", [user("Odd")], at=JUNE + 1)
    describe = claude_past._describe

    def fails(file: Any) -> Any:
        if file.name == "odd":
            raise RuntimeError("nobody thought of this")
        return describe(file)

    monkeypatch.setattr(claude_past.FILES, "_describe", fails)
    assert await Device(tmp_path).titles() == ["Good"]


async def test_an_endless_row_is_not_read_into_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tailing, "LONGEST_ROW", 300)
    longest = 0
    as_object = jsontext.as_object

    def measured(raw: Any) -> Any:
        nonlocal longest
        longest = max(longest, len(raw))
        return as_object(raw)

    monkeypatch.setattr("rc_client.agents.past_files.as_object", measured)
    monkeypatch.setattr(transcripts, "as_object", measured)
    monkeypatch.setattr(claude_past, "TAIL_BYTES", 300)
    path = transcript("s1", [user("Start"), user("x" * 5000), assistant(text("Last"), JUNE, "m1")])
    settings = {"type": "permission-mode", "permissionMode": "plan"}
    written(path, [settings], JUNE)
    assert await Device(tmp_path).titles() == ["Start"]
    assert transcripts.latest_settings(path) == {"permission_mode": "plan"}
    assert longest == 300


def test_the_rows_of_a_running_session_are_spared_as_well() -> None:
    tailer = transcripts.TranscriptTailer(path="", cwd="")
    odd = {"type": ["user"], "message": [None]}
    assert tailer.only_names([odd]) is False
    assert spared(tailer.translate, odd) == []
