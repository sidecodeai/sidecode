"""What a restart of the client would cut short, which an update waits for (A36, A56, A86).

An agent the client runs itself ends with it, so the update waits while a session of such an agent
works or waits on the person. An agent in a process of its own goes on without the client, and the
next one takes its session up as it was left (`carry_over.py`): Claude Code in a terminal the client
is attached to, and Codex on the shared app-server. Such a session holds an update back only for the
moments in which the client is doing something to it, or holds something for it that the next one
could not go on with.

Messages in Up next hold nothing back, whoever runs their agent: the next client sends them.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from ..agents.base import outlives

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .hub import SessionEntry

# A session in one of these states works, or waits on the person in the middle of its work.
BUSY_STATES = frozenset({"starting", "running", "needs_approval", "needs_input"})


def busy_sessions(entries: Iterable[SessionEntry]) -> int:
    """How many of these sessions a restart would cut short."""
    return sum(1 for entry in entries if is_busy(entry))


def is_busy(entry: SessionEntry) -> bool:
    """Whether a restart now would cut something of this session short.

    What holds the session's lock or its gate is under way, whoever runs the agent: a message that
    goes in, and may have to start the agent's process first, or a command being typed.
    """
    if entry.lock.locked() or entry.gate.locked():
        return True
    if entry.shared is not None:
        return entry.shared.acting
    runner = entry.runner
    return runner is not None and entry.session.state in BUSY_STATES and not outlives(runner)
