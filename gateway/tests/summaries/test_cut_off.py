"""A74: an answer the provider ended at its length is logged as that, and told as `model_failed`."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from rc_gateway.board.llm import Completion, ModelFailure

from .fakes import (
    Scripted,
    done,
    make_rig,
    outcomes,
    row_of,
    summary_answer,
    talking_rig,
    text_of,
)

#: Half an answer, and none: a model that thinks may have spent it all on that.
CUT_OFF = [
    Completion('{"text": "Where it st', cut_off=True),
    ModelFailure("the summary model returned an empty answer", cut_off=True),
]


@pytest.fixture(autouse=True)
def every_level(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)


@pytest.mark.parametrize("answer", CUT_OFF, ids=["half", "none"])
async def test_a_summary_that_was_cut_off(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, answer: Scripted
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")
    rig.model.session_script = [answer]
    row = row_of(await done(rig.ask()))
    assert (row["summary_status"], row["reason"]) == ("behind", "model_failed")
    assert row["untrusted"]["summary"] is None
    assert outcomes(caplog, "session summary") == ["cut_off"]


@pytest.mark.parametrize("answer", CUT_OFF, ids=["half", "none"])
async def test_an_overview_that_was_cut_off(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, answer: Scripted
) -> None:
    rig = await talking_rig(tmp_path, "/work/shop", "/work/shop/api")
    rig.model.overview_script = [answer]
    result = await done(rig.ask("/work/shop"))
    assert (result["overview_status"], result["overview_reason"]) == ("behind", "model_failed")
    assert text_of(result) is None
    assert outcomes(caplog, "project overview") == ["cut_off"]


async def test_an_answer_that_was_whole_by_then_counts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    rig = await make_rig(tmp_path)
    rig.open()
    rig.say("a question", "an answer")
    said = f"{summary_answer('All of it.')} I hope that this h"
    rig.model.session_script = [Completion(said, cut_off=True)]
    assert row_of(await done(rig.ask()))["untrusted"]["summary"] == "All of it."
    assert outcomes(caplog, "session summary") == ["done"]
