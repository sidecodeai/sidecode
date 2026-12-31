"""Whether a Claude Code of the device's is working, by what it says of itself (A84).

A turn of its own opens with `init` and ends with a result. An app sees another one: that can stay
open for subagents, several of the CLI's can follow each other in it, and the CLI begins some by
itself, to report on what it had left in the background. So the two are kept apart.

With `SAYS_STATE` in its environment the CLI also says when it works and when it is `idle`, its word
that nothing is left: no prompt it has read, and no subagent whose end it would report. A prompt can
cross that word on its way to it, and a command left running in the background does not delay it.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
from dataclasses import dataclass, field

from claude_agent_sdk import SystemMessage

SAYS_STATE = {"CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS": "1"}
IDLE = "idle"
# The steps in which `running_for` waits.
STEP_S = 1.0


async def running_for(seconds: float, met: asyncio.Event | None = None) -> bool:
    """Wait so long of the time in which the computer runs, or until this is met; whether it was.

    After a standstill a timer that has come due is seen to before what the CLI said meanwhile. So a
    step that took twice its time or more does not count, and that is read during the next one.
    """
    met = met or asyncio.Event()
    steps, loop = math.ceil(seconds / STEP_S), asyncio.get_running_loop()
    step = seconds / steps
    while steps:
        began = loop.time()
        with contextlib.suppress(TimeoutError):
            return await asyncio.wait_for(met.wait(), step)
        if loop.time() - began < 2 * step:
            steps -= 1
    return met.is_set()


def said_state(row: SystemMessage) -> str | None:
    """The state the CLI says it is in from now on, or None for a row about anything else."""
    if row.subtype != "session_state_changed":
        return None
    return str((row.data or {}).get("state"))


@dataclass(slots=True)
class AtWork:
    """What is known of the turn the CLI is at. One that has said nothing is at none."""

    # Whose it is, in the words of `turn_started`: `agent` until it takes a prompt of ours, and
    # None between two turns.
    turn: str | None = None
    # Set where it says that nothing is left to do.
    rested: asyncio.Event = field(default_factory=asyncio.Event)

    def begins(self) -> None:
        self.turn = self.turn or "agent"
        self.rested.clear()

    def takes_prompt(self) -> None:
        self.turn = "remote"
        self.rested.clear()

    def ends(self) -> None:
        """A result. Whether another turn follows is not known yet."""
        self.turn = None

    def says(self, state: str) -> None:
        if state == IDLE:
            self.turn = None
            self.rested.set()
        else:
            self.rested.clear()
