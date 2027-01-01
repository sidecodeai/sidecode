"""The interface every agent adapter implements, plus the translator output type.

Translators are pure: they turn one agent message into a list of `Emit`s, which
the adapter hands to the session channel. Keeping them side-effect free is what
makes them testable against recorded fixtures without running an agent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from ..models import UNSET, Command, SpeedSetting

# Every agent that drops the earlier part of a conversation to make room says
# the same thing to the apps, so the line lives here rather than once per
# translator: a reader should not have to learn two wordings for one event.
COMPACTION_NOTICE = "Context was compacted; earlier turns are summarised."

TOOL_KINDS = (
    "shell",
    "read",
    "edit",
    "write",
    "search",
    "web",
    "mcp",
    "subagent",
    "todo",
    "other",
)


@dataclass(slots=True)
class Emit:
    """One event to publish. `delta` marks coalesced streaming appends."""

    kind: str
    fields: dict[str, Any] = field(default_factory=dict)
    delta: bool = False


def undelivered(failure: Exception) -> str:
    """What follows the bubble of a message its agent did not get, whichever agent it is.

    The reason belongs there: the reply has it too, and the gateway waits a minute for one.
    """
    return f"your message did not reach the agent; send it again ({str(failure)[:300]})"


@dataclass(slots=True)
class SendResult:
    accepted: str
    queued_id: str | None = None


@runtime_checkable
class SessionRunner(Protocol):
    """A live agent session driven by the daemon."""

    agent: str

    async def start(self) -> None: ...

    async def send(
        self,
        text: str,
        attachments: list[dict[str, Any]] | None = None,
        source: str = "remote",
        block_id: str | None = None,
    ) -> None:
        """Start a turn. ``source`` is the protocol trigger: `remote`, `terminal` or `queue`.

        ``block_id`` reuses an existing bubble instead of opening a new one, so a
        message already shown as pending is replaced in place when it goes out.
        Amendment A12: for a message an app sent, it is that request's id.
        """
        ...

    async def interrupt(self) -> bool: ...

    async def approve(self, request_id: str, option_id: str, message: str | None) -> bool: ...

    async def answer(self, request_id: str, answers: dict[str, Any]) -> bool: ...

    async def apply_settings(
        self,
        model: str | None,
        permission_mode: str | None,
        effort: str | None,
        speed: SpeedSetting = UNSET,
    ) -> None:
        """Change what the request named. `None` leaves a setting alone.

        `speed` is the exception: `None` is the agent's standard speed and
        `UNSET` is a request that never mentioned it (amendment A21).
        """
        ...

    async def close(self) -> None:
        """Let go of the session here. What runs elsewhere runs on."""
        ...

    async def shutdown(self) -> None:
        """End the session for good, then let go of it (amendment A39).

        `close` is the device stepping back from something that may not be
        only its own — a Codex thread a terminal could still be in, a Grok
        session the leader holds for every client. `shutdown` is the person
        closing the session: the turn is stopped and what the device holds for
        the agent is ended before `close` runs, so nothing of the session is
        left running on the machine.
        """
        ...

    @property
    def busy(self) -> bool: ...

    @property
    def supports_steer(self) -> bool: ...

    async def steer(self, text: str, block_id: str | None = None) -> bool: ...

    async def commands(self) -> list[Command]:
        """The slash commands this session offers right now; empty when none (A27)."""
        ...

    async def command(self, name: str, argument: str | None, block_id: str) -> None:
        """Run one slash command on an idle session (A27).

        The runner echoes it as a `user_message` under ``block_id`` with the
        text the user typed (`/name argument`) and reports the outcome as
        events. Raises `RcError("not_found")` for a name it does not offer.
        """
        ...


@runtime_checkable
class AttachmentSteering(Protocol):
    """A runner that can steer a running turn with a message's files as well.

    `SessionRunner.steer` carries words alone. The hub steers a message that
    has attachments only into a runner that also has this; any other queues
    it, so the files go out with the words once the turn has ended.
    """

    async def steer_with_attachments(
        self, text: str, attachments: list[dict[str, Any]], block_id: str | None = None
    ) -> bool:
        """`steer`, with the files the app uploaded (`AttachmentUpload`, 4.8).

        False means the agent was not steered, and nothing of the message
        reached it; a file the agent can never take raises instead.
        """
        ...


@runtime_checkable
class KeepsTurnsOpen(Protocol):
    """A runner whose turn can outlast what its agent does itself (A84).

    Claude Code hands work to subagents and is idle itself while the turn stays open for them. What
    is sent then does not wait for the turn: `send` and `command` put it into the open one. The
    runner calls its `on_turn_end` whenever its agent has become idle, the turn over or not.
    """

    @property
    def agent_idle(self) -> bool:
        """Whether the agent itself has nothing to do: no turn runs, or one is only kept open."""
        ...


def agent_idle(runner: SessionRunner) -> bool:
    """Whether a message or a command can go to the agent now, rather than wait or steer (A84)."""
    return runner.agent_idle if isinstance(runner, KeepsTurnsOpen) else not runner.busy


@runtime_checkable
class Outlives(Protocol):
    """A runner whose agent may run in a process that goes on when the client stops (A86).

    Codex on the shared app-server is the one. What the client knows of the session is written down
    as it stops, and the next client goes on with the turn instead of finding a new one.
    """

    @property
    def outlives_client(self) -> bool:
        """Whether a turn under way goes on without the client, and the next one can take it up."""
        ...

    def carried(self) -> dict[str, Any]:
        """What the next client needs for that, as JSON values; asked once, as the client stops."""
        ...


def outlives(runner: object) -> bool:
    """Whether what this runner's agent is doing goes on when the client stops (A86)."""
    return isinstance(runner, Outlives) and runner.outlives_client
