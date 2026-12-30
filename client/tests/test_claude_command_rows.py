"""What Claude Code 2.1.358 writes for a command typed in its terminal, read back.

The rows were recorded in a terminal of their own against a stand-in for the API. A command the
model answers opens with the message the CLI shows for it, and one only the person hears of is a
`system` row: neither is the shape amendment A32 was written from.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.base import Emit
from rc_client.agents.claude.transcripts import COMMAND_OUTPUT, NameRows, TranscriptTailer

RECORDED = json.loads(
    (Path(__file__).parent / "fixtures" / "claude" / "command-rows-2.1.358.json").read_text(
        encoding="utf-8"
    )
)["rows"]


def tailer() -> TranscriptTailer:
    return TranscriptTailer(path="/dev/null", cwd="/repo")


def read(reader: TranscriptTailer, name: str) -> list[Emit]:
    return [emit for row in RECORDED[name] for emit in reader.translate(row)]


def said(emits: list[Emit]) -> list[tuple[str, Any]]:
    return [
        (str(emit.fields["text"]), emit.fields["source"])
        for emit in emits
        if emit.kind == "user_message"
    ]


@pytest.mark.parametrize(
    ("name", "typed"),
    [
        ("skill", "/tidy notes.md 请整理"),
        ("command", "/explain notes.md"),
        ("init", "/init"),
        ("compact", "/compact keep the names"),
        ("compact failed", "/compact"),
        ("model kept", "/model"),
        ("model set", "/model"),
        ("effort set", "/effort"),
        ("rename", "/rename Tidy names"),
        ("context", "/context"),
        ("limit menu", "/rate-limit-options"),
    ],
)
def test_every_command_is_the_persons_words_once(name: str, typed: str) -> None:
    assert said(read(tailer(), name)) == [(typed, "terminal")]


@pytest.mark.parametrize("name", ["skill", "command", "init"])
def test_a_command_the_model_answers_is_a_turn(name: str) -> None:
    reader = tailer()
    typed, expansion, answer = RECORDED[name]

    reader.translate(typed)
    assert reader.busy is False
    assert reader.translate(expansion) == []
    assert (reader.busy, reader.turn_trigger) == (True, "terminal")
    assert [emit.kind for emit in reader.translate(answer)][-1] == "assistant_text"


@pytest.mark.parametrize("name", ["model kept", "model set", "effort set", "context", "limit menu"])
def test_a_command_the_cli_answers_is_none_and_its_answer_is_reported(name: str) -> None:
    reader = tailer()
    for row in RECORDED[name]:
        reader.translate(row)
        assert reader.busy is False
    assert [emit.kind for emit in read(tailer(), name)].count(COMMAND_OUTPUT) == 1


@pytest.mark.parametrize(
    ("name", "level", "reason"),
    [
        (
            "compact failed",
            "error",
            "Error during compaction: API Error: 400 the stand-in refuses to summarise",
        ),
        (
            "compact blocked",
            "error",
            "Compaction blocked by PreCompact hook: [echo not now >&2; exit 2]: not now",
        ),
        ("nothing to compact", "info", "Not enough messages to compact."),
    ],
)
def test_why_nothing_was_compacted_is_told_in_the_cli_s_words(
    name: str, level: str, reason: str
) -> None:
    [notice] = [emit for emit in read(tailer(), name) if emit.kind == "notice"]
    assert notice.fields == {"level": level, "text": reason}


def test_no_other_answer_is_told() -> None:
    compactions = ("compact", "compact failed", "compact blocked", "nothing to compact")
    others = [name for name in RECORDED if name not in compactions]
    assert not [emit for name in others for emit in read(tailer(), name) if emit.kind == "notice"]

    failed = {**RECORDED["compact failed"][1], "commandRun": {"command": "context", "args": ""}}
    assert [emit.kind for emit in tailer().translate(failed)] == [COMMAND_OUTPUT]


@pytest.mark.parametrize(
    ("name", "typed"),
    [
        ("shell", "! echo hi"),
        ("shell with an error", "! ls /nowhere-at-all; echo a <b> & c"),
        ("shell unanswered", "! echo hi"),
    ],
)
def test_a_shell_command_is_the_person_s_words_and_its_output_is_not(name: str, typed: str) -> None:
    assert said(read(tailer(), name)) == [(typed, "terminal")]


def test_a_shell_command_the_model_answers_is_a_turn() -> None:
    reader = tailer()
    typed, printed, answer = RECORDED["shell"]

    reader.translate(typed)
    assert reader.busy is False
    assert reader.translate(printed) == []
    assert (reader.busy, reader.turn_trigger, reader.typed) == (True, "terminal", True)
    assert [emit.kind for emit in reader.translate(answer)][-1] == "assistant_text"
    assert reader.busy is False


def test_a_shell_command_nobody_answers_is_none() -> None:
    """With `respondToBashCommands` off, a session seemed to run until its next message."""
    reader = tailer()
    read(reader, "shell unanswered")
    assert reader.busy is False


@pytest.mark.parametrize("text", ["<bash-input>ls</bash-input>", "<bash-stdout>what is this?"])
def test_a_message_that_only_looks_like_one_is_the_person_s(text: str) -> None:
    reader = tailer()
    row = {**RECORDED["shell"][0], "message": {"content": text}, "origin": {"kind": "human"}}
    assert said(reader.translate(row)) == [(text, "terminal")]
    assert reader.busy is True


def test_an_answer_for_the_person_alone_leaves_a_running_turn_alone() -> None:
    reader = tailer()
    reader.translate(RECORDED["skill"][0])
    reader.translate(RECORDED["skill"][1])

    read(reader, "model kept")

    assert reader.busy is True


def test_the_same_skill_typed_twice_is_two_messages() -> None:
    reader = tailer()
    assert len(said(read(reader, "skill") + read(reader, "skill"))) == 2


def test_the_rows_of_a_rename_are_no_activity() -> None:
    """A55: whoever types it, the session keeps its place in the list."""
    assert NameRows().only(RECORDED["rename"], now=100.0)
    assert not NameRows().only(RECORDED["context"], now=100.0)
    assert not NameRows().only([*RECORDED["rename"], *RECORDED["skill"]], now=100.0)
