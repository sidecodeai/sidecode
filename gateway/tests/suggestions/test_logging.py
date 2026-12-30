"""A83: every suggestion worked on writes one log line, with ids and counts and never a text."""

from __future__ import annotations

import logging

import pytest

from rc_gateway.board.policy import BoardRefusal

from ..board.fakes import DEVICE, OWNER, SESSION, person, reply
from ..board.test_logging import everything
from .fakes import Rig, answer, make_rig

FIELDS = {
    "session_id",
    "device_id",
    "username",
    "outcome",
    "events",
    "rounds",
    "window_chars",
    "ms",
}
TOKENS = {"input_tokens", "output_tokens"}


def secret_rig() -> Rig:
    rig = make_rig()
    rig.host.history[SESSION] = [
        person(1, "SECRET-REQUEST rotate the password"),
        reply(2, "SECRET-REPLY it is hunter2. Shall I store it?"),
    ]
    rig.model.script = [answer("SECRET-SUGGESTION yes, store it")]
    return rig


def runs(caplog: pytest.LogCaptureFixture) -> list[dict[str, object]]:
    return [
        dict(record.fields)  # type: ignore[attr-defined]
        for record in caplog.records
        if record.getMessage() == "suggestion run"
    ]


async def test_a_suggestion_is_one_line_of_ids_and_counts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    rig = secret_rig()
    assert (await rig.get())["text"] == "SECRET-SUGGESTION yes, store it"
    # The held answer is told without a line of its own: nothing was done for it.
    await rig.get()
    (line,) = runs(caplog)
    assert set(line) == FIELDS | TOKENS
    assert (line["session_id"], line["device_id"], line["username"]) == (SESSION, DEVICE, OWNER)
    assert (line["outcome"], line["events"], line["rounds"]) == ("suggested", 2, 1)
    assert (line["input_tokens"], line["output_tokens"]) == (1200, 40)
    assert "SECRET" not in everything(caplog)


@pytest.mark.parametrize(
    ("raw", "outcome"),
    [(answer(None), "none"), ("SECRET-ANSWER that is no object", "invalid_output")],
)
async def test_the_line_tells_no_reply_from_an_answer_that_was_none(
    caplog: pytest.LogCaptureFixture, raw: str, outcome: str
) -> None:
    caplog.set_level(logging.DEBUG)
    rig = secret_rig()
    rig.model.script = [raw]
    assert await rig.get() == {"text": None, "reason": "none"}
    (line,) = runs(caplog)
    assert line["outcome"] == outcome and set(line) == FIELDS | TOKENS
    assert "SECRET" not in everything(caplog)


async def test_what_stopped_a_suggestion_is_named(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    rig = secret_rig()
    rig.host.failing = "silent"
    await rig.get()
    rig.host.failing = None
    rig.model.script = [RuntimeError("no text of anybody's")]
    await rig.get()
    rig.model.script = [BoardRefusal("quota_exceeded")]
    await rig.get()
    assert [line["outcome"] for line in runs(caplog)] == [
        "history_unavailable",
        "model_failed",
        "refused:quota_exceeded",
    ]
    assert all(set(line) == FIELDS for line in runs(caplog))
    assert "SECRET" not in everything(caplog)
