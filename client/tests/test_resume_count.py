"""Whose turn counts among the three resumes that may meet the usage limit again (7.2).

The device stops after the third, whatever Claude Code does by itself in between. What the person
begins, from an app or in the terminal, is counted anew; a turn the device or Claude Code itself
went on with never is, however little of it the device has read.
"""

from __future__ import annotations

import itertools
from typing import Any

import pytest

from rc_client.sessions import shared as shared_module
from rc_client.sessions.attach import TurnHook
from rc_client.sessions.resume import OUT_OF_ATTEMPTS, RESUME_PROMPT
from tests.test_claude_own_continue import FAR_OUT as FAR
from tests.test_claude_own_continue import (
    MINUTE,
    RECORDED,
    SET,
    STOPPED,
    TYPED,
    Opened,
    Rows,
    Session,
    line,
    ours,
    reset_of,
)
from tests.test_claude_own_continue import opened as opened
from tests.test_claude_subagents import assistant, user_row
from tests.test_claude_subagents import mirrored as mirrored

ROWS = RECORDED["three times"]
STOP, OWN = ROWS[1], ROWS[6]
PERSON = user_row("and on", "u9", **TYPED)
_numbers = itertools.count()


def fresh(*rows: dict[str, Any]) -> Rows:
    return [{**row, "uuid": f"row-{next(_numbers)}"} for row in rows]


async def begun(opened: Opened) -> Session:
    session: Session = await opened(ROWS)
    await session.reads(ROWS[:1])
    return session


async def fires(session: Session) -> bool:
    """Whether a resume goes out once its time has passed; its row is read then."""
    before = len(session.sent)
    if len(await session.after_the_reset(ROWS)) == before:
        return False
    await session.reads(fresh(ours(RESUME_PROMPT, f"resume-{before}")))
    return True


async def met(session: Session, times: int, *words: str) -> None:
    """The limit stops a turn and that many resumes after it, the last with these words."""
    for _ in range(times):
        await session.reads(fresh(STOP))
        assert await fires(session)
    await session.reads(fresh(STOP), *(fresh(line(word)) for word in words))


async def resumes_left(session: Session, *words: str) -> int:
    """How many more go out while every turn meets the limit, up to five."""
    for sent in range(5):
        await session.reads(fresh(STOP, *(line(word) for word in words)))
        if not await fires(session):
            return sent
    return 5


async def restarted(session: Session) -> None:
    """The device begins to read behind the prompt of a turn, and sees that it is under way."""
    harness = session.harness
    entry = harness.hub.entry("sess-1")
    assert entry.shared is not None
    entry.session.turn, entry.shared.running = None, False
    harness.mirror._claude.clear()
    await harness.mirror.scan_once()
    await session.reads(fresh(assistant("tool_use")))


def dropped(session: Session) -> bool:
    last = session.harness.events("resume")[-1]
    return (last["status"], last.get("reason")) == ("dropped", OUT_OF_ATTEMPTS)


# --------------------------------------------------------------- the person's


@pytest.mark.parametrize(
    ("times", "words"),
    [(1, [SET]), (2, [SET]), (2, []), (3, [])],
    ids=["one, set", "two, set", "two", "three"],
)
async def test_a_message_from_an_app_is_counted_anew(
    opened: Opened, times: int, words: list[str]
) -> None:
    session = await begun(opened)
    await met(session, times, *words)
    await session.harness.hub.resumes.cancelled_by_person("sess-1")
    await session.reads(fresh(ours("and on", "app-1")))

    assert await resumes_left(session, STOPPED) == 3
    assert dropped(session)


async def test_a_message_from_an_app_into_a_resumed_turn_is_counted_anew(opened: Opened) -> None:
    session = await begun(opened)
    await met(session, 1)
    assert await fires(session)
    await session.harness.hub.resumes.cancelled_by_person("sess-1")

    assert await resumes_left(session) == 3


@pytest.mark.parametrize("hooked", [False, True], ids=["prompt apart", "prompt with the stop"])
@pytest.mark.parametrize(
    "passes",
    [
        [[STOP]],
        [[line(FAR), STOP]],
        [[STOP, line(FAR)]],
        [[STOP], [line(FAR)]],
        [[STOP, line(SET)], [OWN], [line(STOPPED), STOP]],
        [[line(SET), STOP], [OWN], [line(STOPPED), STOP]],
        [[STOP], [line(SET)], [OWN], [line(STOPPED), STOP]],
    ],
    ids=["no word", "far, stop", "stop, far", "far later", "set", "set, stop", "set later"],
)
async def test_a_turn_typed_in_the_terminal_is_counted_anew(
    opened: Opened, monkeypatch: pytest.MonkeyPatch, passes: list[Rows], hooked: bool
) -> None:
    """Even once the device has given up on the turn before it."""
    session = await begun(opened)
    await met(session, 3)
    assert dropped(session)
    reads = [fresh(PERSON), *(fresh(*rows) for rows in passes)]
    if hooked:
        # The hook opens the turn, and the rows are read together later.
        await session.harness.hub.attach_turn(TurnHook("sess-1", "prompt", prompt_kind="person"))
        monkeypatch.setattr(shared_module, "PROMPT_GUARD", 0.0)
        reads = [[*reads[0], *reads[1]], *reads[2:]]
    await session.reads(*reads)

    assert await fires(session)
    assert await resumes_left(session, STOPPED) == 2
    assert dropped(session)


async def test_typing_on_before_the_reset_uses_up_no_resume(opened: Opened) -> None:
    """Somebody whose Claude Code does not go on by itself may try it as often as they like."""
    session = await begun(opened)
    await session.reads(fresh(STOP))
    for _ in range(4):
        await session.reads(fresh(PERSON), fresh(STOP))

    assert session.resumes() == ["scheduled", *["rescheduled"] * 4]
    resume = session.harness.hub.entry("sess-1").session.resume
    assert resume is not None
    assert (resume.at, resume.attempts) == (reset_of([STOP]) + MINUTE, 0)
    assert await fires(session)
    assert await resumes_left(session) == 2


# ------------------------------------------------------------- nobody typed it


@pytest.mark.parametrize("words", [(), (FAR,), (STOPPED,)], ids=["no word", "far", "stopped"])
@pytest.mark.parametrize("restart", [False, True], ids=["", "read from the middle"])
async def test_a_turn_of_the_device_s_own_resume_is_not_typed(
    opened: Opened, words: tuple[str, ...], restart: bool
) -> None:
    session = await begun(opened)
    for number in range(3):
        await session.reads(fresh(STOP, *(line(word) for word in words)))
        assert await fires(session), number
        if restart:
            await restarted(session)
    await session.reads(fresh(STOP, *(line(word) for word in words)))

    assert dropped(session)
    assert not await fires(session)


@pytest.mark.parametrize("restart", [False, True], ids=["", "read from the middle"])
async def test_a_turn_claude_code_goes_on_with_is_not_typed(opened: Opened, restart: bool) -> None:
    session = await begun(opened)
    await met(session, 3, SET)
    for _ in range(3):
        await session.reads(fresh(OWN))
        if restart:
            await restarted(session)
        await session.reads(fresh(line(STOPPED), STOP))
        assert not await fires(session)

    assert session.sent == [RESUME_PROMPT] * 3
    assert dropped(session)
