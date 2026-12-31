"""What Claude Code 2.1.291 writes for a `/compact` typed in its terminal, read back.

It writes the words as it begins with one, as if they were a prompt, which 2.1.358 does not. So they
begin a turn, and every way the command can go has to end it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude.transcripts import TranscriptTailer
from tests.helpers import drained
from tests.test_claude_subagents import MirrorHarness
from tests.test_claude_subagents import mirrored as mirrored
from tests.test_shared_commands import Attach
from tests.test_shared_commands import attach as attach

Rows = list[dict[str, Any]]
RECORDED: dict[str, Rows] = json.loads(
    (Path(__file__).parent / "fixtures/claude/compact-rows-2.1.291.json").read_text("utf-8")
)["rows"]
WORDS, RECORD = RECORDED["cancelled"]


def tailer() -> TranscriptTailer:
    return TranscriptTailer(path="/dev/null", cwd="/repo")


def notices(reader: TranscriptTailer, name: str) -> list[str]:
    emits = [emit for row in RECORDED[name] for emit in reader.translate(row)]
    return [str(emit.fields["level"]) for emit in emits if emit.kind == "notice"]


@pytest.mark.parametrize("name", ["cancelled", "cancelled with words"])
def test_one_that_is_cancelled_ends_as_interrupted(name: str) -> None:
    reader = tailer()
    assert notices(reader, name) == []
    assert (reader.busy, reader.stop_reason) == (False, "interrupted")


@pytest.mark.parametrize(
    ("name", "level"), [("failed", "error"), ("blocked", "error"), ("nothing to compact", "info")]
)
def test_one_that_claude_gives_a_reason_for_is_over_by_itself(name: str, level: str) -> None:
    reader = tailer()
    assert notices(reader, name) == [level]
    assert (reader.busy, reader.stop_reason) == (False, "completed")


@pytest.mark.parametrize("name", ["done", "cancelled, then done"])
def test_one_that_is_done_is_at_it_until_its_answer(name: str) -> None:
    reader = tailer()
    for row in RECORDED[name][:-1]:
        reader.translate(row)
    assert reader.busy
    reader.translate(RECORDED[name][-1])
    assert (reader.busy, reader.stop_reason) == (False, "completed")


@pytest.mark.parametrize(
    "rows",
    [
        [{**WORDS, "message": {"role": "user", "content": "compact the notes"}}, RECORD],
        [WORDS, {**RECORD, "message": {"role": "user", "content": "what a hook has to say"}}],
        [WORDS, {"type": "user", "message": {"role": "user", "content": "go on"}}, RECORD],
    ],
    ids=["another prompt", "another hidden row", "a prompt since then"],
)
def test_nothing_else_ends_a_turn_like_that(rows: Rows) -> None:
    reader = tailer()
    for row in rows:
        reader.translate(row)
    assert reader.busy


async def test_a_message_goes_once_the_person_cancels_their_compact(
    mirrored: MirrorHarness,
) -> None:
    entry = await mirrored.attach()
    mirrored.write([WORDS])
    await mirrored.mirror.tail_once()
    assert entry.session.state == "running"
    message = {"session_id": "sess-1", "id": "m1", "text": "then the tests", "mode": "auto"}
    assert (await mirrored.hub.send(message))["accepted"] == "queued"

    mirrored.write([RECORD])
    await mirrored.mirror.tail_once()
    await drained(entry)

    assert [event["stop_reason"] for event in mirrored.events("turn_completed")] == ["interrupted"]
    assert [text for _, text in mirrored.attachment.injected] == ["then the tests"]


async def test_so_does_one_behind_the_compact_of_an_app(attach: Attach) -> None:
    cli, reader = await attach(), tailer()
    cli.harness.attachment.claude_version = "2.1.291"
    await cli.send("/compact")
    reader.translate(WORDS)
    assert await cli.row("/compact")
    await cli.reads(running=reader.busy)
    assert (await cli.send("then the tests"))["accepted"] == "queued"
    assert cli.injected() == []

    reader.translate(RECORD)
    await cli.reads(running=reader.busy)
    assert (cli.injected(), cli.waiting()) == (["then the tests"], [])
