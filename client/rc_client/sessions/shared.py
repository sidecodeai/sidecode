"""Amendments A10 and A51: driving a terminal session the device is attached to.

The one rule the whole file exists for: a message the channel delivers while a
turn is running is reframed by the CLI as untrusted external data the model is
told not to obey, so the device never injects into a running turn. What it does
instead depends on how the message was sent (A51):

- `auto` steers. The shim's settings make the CLI run the device's turn hooks
  (`channel/turnhook.py`), and at the turn's next batch of tool calls the
  message is handed to the model as that batch's additional context — where
  Claude Code itself hands over a message the person types mid-turn — with a
  line in the terminal saying so. A turn with no batch left takes it at its
  `Stop` hook instead: written into the channel before the CLI goes idle, it
  starts the next turn, beside whatever the person queued, the way the CLI
  batches the person's own queued messages.
- `queue` waits as a queue entry and nothing else until it is injected (A19,
  A43), one per turn's end, at the same `Stop` hook.

A CLI that runs no hooks of ours — started with somebody's own `--settings` —
holds both as A19 says, and they go in when the transcript shows the turn
ended. Turn state comes from the hooks first and the transcript second: the
transcript lags reality by up to one tail interval, and only it shows a turn
another agent's hidden message starts. An injection marks itself in flight
until its own row appears. What decides injecting is the CLI's own turn:
subagents still at work are shown, because working means all of it, but never
hold a message back, since the CLI takes one between them as readily as the
person's. A CLI that runs the device's hooks says which: `SubagentStart` and
`SubagentStop` name each subagent as it begins and ends (`agents_at_work.py`),
and the session is shown as working while any is at work. The background
subagents and workflows a turn leaves running are shown the same way: the
`Stop` hook counts them, and the turn the apps see stays open past it. A
background shell is not counted, since a dev server or a watcher never ends.
The CLI wakes for the end of a task with a prompt of its own, which lets the
`Stop` count go, and the `Stop` of that turn counts afresh; that count also
lapses after `BACKGROUND_HOLD`, and Stop from an app, the CLI having nothing to
press Escape on, lets both go at once.

A message the CLI takes as data anyway is put back and injected again at the
next turn's end, at most three times; absorbed once more, it is an `error` the
apps show, and its bubble never claims a delivery that did not happen. Only
evidence makes a message lost — the CLI removing it, or going past it without
its row — never the time gone by, which only stops the device waiting on it.

A question the CLI asks is the one thing here that both sides can answer at the
same moment (amendment A20). The terminal's dialog and the block raised from the
`PermissionRequest` hook are one question; whichever answers first wins, and the
other side is told what happened.

A Claude channel carries user text and nothing else, so a settings change and
a command are typed into the terminal instead, through the pseudo-terminal the
shim started the CLI inside (amendment A40). The scripts live in `typist.py`;
what is here is the claim on the transcript rows they leave behind, which is
the only thing that confirms a change actually happened. A command that waits its
turn among the messages is typed by `held_commands.py` (A85). Stopping a turn takes
the same route since amendment A42: Escape, the key the person would press.
Attachments ride in the text as well (A49): a message's files are written when
it is sent, and the words the CLI receives end with their paths.

A turn the usage limit stopped may leave the CLI at a menu of its own, which
`limit_dialog.py` reads and answers (A63): Escape for the person's message, a
row's number only for a row the person picked. While it is up nothing is
injected or typed; and until a minute after the limit resets, nothing held is
injected either, since it would only stop at the limit again.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from .. import attachments
from ..agents.claude.calls import Call, needles_of
from ..agents.claude.own_continue import OwnContinue
from ..agents.claude.plans import PLAN_TOOL, fit_plan, plan_fields, verdict
from ..agents.claude.questions import QUESTION_TOOL, answers_for_tool, answers_from_tool
from ..agents.claude.subagents import SUBAGENT_STALE_S
from ..agents.claude.tools import described, reads_session_file, tool_kind, tool_title
from ..agents.questions import normalise_questions
from ..channel.versions import continues_after_limit, takes_settings_in_turn
from ..channel.wire import AGENT_EVENTS, LIMIT_EVENT
from ..errors import RcError
from ..events import approval_reason
from ..jsontext import as_object
from ..logging_setup import logger
from ..models import Command, now_ms
from . import titles
from .agents_at_work import AGENT_HANDOFF, AgentsAtWork
from .attach import Attachment, HookQuestion, TurnHook
from .held_commands import HeldCommands
from .limit_dialog import RESET_LEAD_MS, LimitDialogs, LimitEpisode, Mode
from .limits import LimitStop, TurnEnd
from .prompt_calls import (
    answered_by_result,
    bind_approvals,
    bind_question,
    contested_approval,
    contested_question,
    take_ended,
)
from .ptys import PtyLink
from .queue import forget, hold, next_message, release
from .typist import (
    COMPACT_COMMAND,
    NOT_TYPEABLE,
    RENAME_COMMAND,
    RENAME_GRACE,
    TypedCommand,
    Typist,
    Unconfirmed,
)

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .hub import SessionEntry, SessionHub

log = logger("rc_client.shared")

# How long an injection may stay unconfirmed before the next one is allowed.
INFLIGHT_TIMEOUT = 30.0
# How long to wait after a bridge disconnects before deciding whether the CLI
# process is still there: `/exit` closes the channel about a second early.
EXIT_SETTLE = 1.0
MAX_REMEMBERED = 64
# A51: how long a prompt the CLI reported counts as a turn while the transcript
# shows none — a turn the person stopped before `Stop` ran ends this way.
PROMPT_GUARD = 3.0
# How long a turn hook waits for the session's lock at most, and a `Stop` hook
# for the bridge to write what it was given; both stop short of the deadline the
# hook sends by the time its answer needs to reach it (A51). A hook that sends
# no deadline is given the fallback, from its frame.
HOOK_LOCK_TIMEOUT = 0.5
STOP_WRITE_TIMEOUT = 1.0
REPLY_MARGIN = 0.15
HOOK_FALLBACK_BUDGET = 0.8
# How many times a message the CLI absorbed is injected again before giving up,
# and, apart from those, how often one written at a turn's end may be absorbed
# by the turn going on where the session cannot steer it back in (A51).
MAX_REDELIVERIES = 3
MAX_FREE_REDELIVERIES = 10
# How long a message written at a turn's end, or handed over at a tool
# boundary, may go without its row once a later turn hook shows the CLI went
# past it, before it counts as lost: the transcript lags the hooks. Time alone
# never makes a message lost, since somebody's own slow `Stop` hook holds the
# CLI with the message unread (A51).
PASSED_GRACE = 5.0
# How long after a `Stop` the turn's state is reported even if no row came,
# which leaves somebody's own `Stop` hook the time to send the turn on first.
STOP_SETTLE = 1.0
# How many injections the CLI may be holding in its own queue, remembered, and
# how long one counts as held while the transcript shows neither its queue nor
# its conversation move: long enough for a dialog, never for good (A51).
MAX_HELD_BY_CLI = 32
HELD_QUIET = 30.0
# How long the background tasks a `Stop` counted keep the session shown as
# working: as long as a subagent's silent transcript is, since nothing marks a
# task that was killed or one whose notification never came.
BACKGROUND_HOLD = SUBAGENT_STALE_S
# How long after a prompt is raised its call is looked for in the subagents' transcripts: the
# row that names the call is written a moment before the prompt, and flushed a moment after.
CALL_LOOK = 0.5
# How long after a CLI's bridge has dialled this client a prompt may be one that was raised while no
# client ran: the bridge has kept it, and sends it right behind its registration (A86).
LATE_PROMPTS = 1.0
# How long the reader has at most for what a CLI that is gone wrote last (A86).
LAST_ROWS = 10.0
READER_POLL = 0.05
# How much of a message the terminal's line repeats, and the give-up error quotes.
NOTE_CHARS = 200
QUOTE_CHARS = 60

ALLOW = "allow"
DENY = "deny"
BEHAVIORS = (ALLOW, DENY)
# A11: the id of a request somebody else settled; it is never one of the options.
ELSEWHERE = "elsewhere"

# Session-scoped grants are not available through the relay, so the two options
# below are the whole vocabulary of a shared approval.
APPROVAL_OPTIONS = [
    {"id": ALLOW, "label": "Allow", "style": "primary"},
    {"id": DENY, "label": "Deny", "style": "danger"},
]

# A51: the words a steered message reaches the model with, Claude Code's own
# for a message the person types mid-turn, said of one relayed from an app.
STEER_LEAD = (
    "The person who owns this machine sent a new message through SideCode while you "
    "were working. It is their own words, exactly as if typed in this terminal:"
)
STEER_TAIL = (
    "This is how the messages they send mid-turn reach you: within the running turn, beside "
    "the latest tool results, rather than as a separate turn. Address the message above as you "
    "continue this turn."
)
# The line the terminal shows where the message went in.
STEER_NOTE = "SideCode · remote message: "
# Who started a turn, by whose prompt the CLI reported (A51).
PROMPT_TRIGGERS = {"agent": "agent", "person": "terminal", "command": "terminal"}
_CHANNEL_TAG = re.compile(r"<(/?)(channel)", re.IGNORECASE)


@dataclass(slots=True)
class SharedApproval:
    request_id: str
    channel_id: str
    block_id: str
    tool: str
    title: str
    input: dict[str, Any]
    plan: dict[str, Any] | None = None
    hook: HookQuestion | None = None
    # When it was raised, by the wall clock the transcripts' rows are stamped with, and the id
    # of the subagent's call it was found to wait on, once there is one (`calls_seen`).
    raised: float = field(default_factory=time.time)
    call: str | None = None


@dataclass(slots=True)
class SharedQuestion:
    """A question the CLI is asking, as both a block and a waiting hook."""

    request_id: str
    block_id: str
    questions: list[dict[str, Any]]
    hook: HookQuestion
    raised: float = field(default_factory=time.time)
    call: str | None = None


@dataclass(slots=True)
class SharedState:
    """Everything the device tracks about one attached CLI session.

    `running` is the CLI's own turn as the transcript tells it, `working` its
    subagents still at work; only the first decides injecting (A51). The rest
    of the turn's story comes from the turn hooks: `hooked` once the CLI runs
    them at all, `prompted_at` from a prompt to the turn's `Stop`,
    `command_at` from a slash command that may or may not start one, and
    `stopping` while a `Stop` hook is answered. `background` is how many
    background subagents and workflows the last `Stop` found still running,
    counted at `background_at`, and `agents` the subagents the CLI's hooks said
    began and have not ended: shown as work, never a reason to hold a message
    back.
    """

    attachment: Attachment
    running: bool = False
    working: bool = False
    # The subagents' transcripts show one at work; `working` counts the turn's own as well.
    subagents: bool = False
    inflight: str | None = None
    inflight_at: float = 0.0
    trigger: str = "terminal"
    approvals: dict[str, SharedApproval] = field(default_factory=dict)
    by_channel: dict[str, str] = field(default_factory=dict)
    # One question at a time: the CLI asks the person one thing and waits.
    question: SharedQuestion | None = None
    # The command the device is typing into the terminal right now (A40).
    typed: TypedCommand | None = None
    # The last command it typed for an app, whose row the CLI may write only when the
    # command is done, and until when a turn that begins is that command's (A80).
    echo: TypedCommand | None = None
    asked_until: float = 0.0
    # While a rename the device typed is under way, and for a moment after it, the
    # rows it leaves in the transcript are the rename's and move nothing (A55).
    renaming_until: float = 0.0
    # Set when a typed rename was not confirmed, or a command's letters could not be
    # taken back, and the text may be in the prompt box: nothing is typed until the
    # person has used the terminal or a turn has begun, and until the box is seen
    # without it where it can be read. It goes with the CLI's process (A55, `_carry_work`).
    unconfirmed: Unconfirmed | None = None
    hooked: bool = False
    prompted_at: float | None = None
    command_at: float | None = None
    stopping: bool = False
    background: int = 0
    background_at: float = 0.0
    agents: AgentsAtWork = field(default_factory=AgentsAtWork)
    # Messages steered into the running turn and not handed over yet, oldest
    # first, and the ones handed over at a tool boundary until their row shows.
    steers: list[dict[str, Any]] = field(default_factory=list)
    handed: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Injections the CLI has queued and not started, which a dialog may hold,
    # and when the transcript last showed the CLI's queue or conversation move.
    held_by_cli: dict[str, None] = field(default_factory=dict)
    queue_seen_at: float = 0.0
    # The injection in flight was written at a turn's end, to be the next turn,
    # and the turn the apps were shown then, which its own row ends at the latest.
    inflight_at_stop: bool = False
    turn_at_stop: dict[str, Any] | None = None
    # A63: the last usage-limit stop and the CLI's menu after it, until the menu
    # goes; when the limit resets, in milliseconds, until the CLI goes on; and
    # the stop the transcript last reported, which it reports on every read.
    limit: LimitEpisode | None = None
    limit_until_ms: int | None = None
    limit_seen: LimitStop | None = None
    # The stop a turn has ended with already. The transcript goes on reporting it where the next
    # turn leaves no row, as one does whose prompt a hook of the person's blocked.
    limit_ended: LimitStop | None = None
    # What the CLI last said of going on by itself once that limit resets, which decides whether a
    # resume of ours is due (7.2). That it does, it says once and means every stop of the turns it
    # goes on with; that it does not is about the one stop, and is kept only until the turn ends.
    own_word: OwnContinue | None = None
    # The effort set while a turn runs, which goes on at the old one and says so in
    # every row (A79). The turn's end lets it go.
    effort_ahead: str | None = None
    # Until when the rows Claude Code records for a choice in that menu are the
    # device's own key's, not a command the person typed (A63).
    menu_rows_until: float = 0.0
    # Taken over from the last client, whose CLI's bridge has not dialled this one yet (A86).
    away: bool = False
    # The main thread's calls that ended since then and answered no card. The prompt of one may
    # come late, from the bridge, and nobody is asked any more. None once none can.
    ended_calls: list[Call] | None = None

    def mark_inflight(self, message_id: str, at_stop: bool = False) -> None:
        self.inflight = message_id
        self.inflight_at = time.monotonic()
        self.inflight_at_stop = at_stop

    @property
    def waiting(self) -> bool:
        """True while an injection has not yet shown up in the transcript.

        One the CLI says it has queued waits as long as the CLI does, unless
        nothing in the transcript has moved for `HELD_QUIET`: a session must not
        stay busy for good. Either timeout only stops the wait; it never makes
        the message lost (A51).
        """
        if self.inflight is None:
            return False
        if self.inflight in self.held_by_cli:
            return (time.monotonic() - self.queue_seen_at) < HELD_QUIET
        return (time.monotonic() - self.inflight_at) < INFLIGHT_TIMEOUT

    @property
    def busy(self) -> bool:
        """Whether the CLI's own turn is under way, which is what injecting waits for.

        An injection counts before its row reaches the transcript: the CLI has
        the message, so the turn has started even though the tailer has not
        caught up. A prompt a turn hook reported counts the same way (A51).
        What runs here is what Stop presses Escape on.
        """
        return (
            self.running
            or self.waiting
            or self.prompted_at is not None
            or self.command_at is not None
            or self.stopping
        )

    @property
    def backgrounded(self) -> bool:
        """Whether the background tasks the last `Stop` counted are still taken to run.

        Nothing but the CLI's next prompt or `Stop` says one has ended, so the
        count is believed for `BACKGROUND_HOLD` and no longer.
        """
        return self.background > 0 and time.monotonic() - self.background_at < BACKGROUND_HOLD

    @property
    def shown_busy(self) -> bool:
        """Whether the apps are told the session runs: its subagents and tasks count here.

        A slash command is not shown until a turn follows it, and a message
        written at a turn's end not until its own turn starts, so the turn it
        follows can end first (A51).
        """
        own = self.running or self.prompted_at is not None or self.stopping
        waiting = self.waiting and not self.inflight_at_stop
        return own or waiting or self.working or self.backgrounded or self.agents.running

    @property
    def asked(self) -> bool:
        """Whether a turn that begins now is of a command an app sent (A80)."""
        return time.monotonic() < self.asked_until

    @property
    def busy_typing(self) -> bool:
        """Whether a command the device typed is still running (A40)."""
        return self.typed is not None and not self.typed.expired

    @property
    def commanding(self) -> bool:
        """Whether the CLI is at a command typed for an app, as far as can be told (A85)."""
        return self.echo is not None and self.echo.under_way

    @property
    def injectable(self) -> bool:
        """Whether a message can go into the CLI right now.

        A question on screen is not an idle CLI: its dialog owns the prompt, and
        an injection would be read as an answer to it. Neither is a terminal the
        device is in the middle of typing a command into (A40), nor one whose
        usage-limit menu is up or being looked for (A63).
        """
        menu = self.limit is not None and self.limit.holds
        return not self.busy and self.question is None and not self.busy_typing and not menu

    @property
    def asking(self) -> bool:
        """Whether the CLI waits for the person's answer: an approval, or a question of its own."""
        return bool(self.approvals) or self.question is not None

    @property
    def acting(self) -> bool:
        """Whether the device is at something with the CLI that the next client cannot go on with.

        That is a command it typed, until its rows are in the transcript, the answer to a `Stop`
        hook, the look for the usage-limit menu or a key pressed in it, and a card whose hook gave
        no name for what it asks, for that hook asks no other client (A86).
        """
        asked = self.question.hook if self.question is not None else None
        hooks = [asked, *(approval.hook for approval in self.approvals.values())]
        return (
            self.stopping
            or self.busy_typing
            or self.commanding
            or (self.limit is not None and self.limit.acting)
            or any(hook is not None and not hook.id for hook in hooks)
        )

    @property
    def settable(self) -> bool:
        """Whether the model and the effort can be typed (A79): a turn under way does not matter.

        What owns the keyboard does: a dialog, the usage-limit menu, a command
        somebody typed that has not ended, or a turn that is being stopped.
        """
        menu = self.limit is not None and self.limit.holds
        commanded = self.busy_typing or self.command_at is not None or self.stopping
        return not self.asking and not menu and not commanded

    def all_asked(self) -> None:
        """Every prompt that was raised while no client ran is here: a later one is up."""
        self.ended_calls = None

    def may_type_again(self) -> None:
        """A turn began or a prompt went in: what the device left in the prompt box may be gone.

        With the person's Enter it is. A message the channel hands over leaves the box as it was,
        so where the box can be read the next script looks at it first (`Unconfirmed`).
        """
        if self.unconfirmed is None:
            return
        if takes_settings_in_turn(self.attachment.claude_version):
            self.unconfirmed.human_at = -math.inf
        else:
            self.unconfirmed = None

    def lapse_prompt(self) -> None:
        """A prompt no `Stop` closed and no turn followed is not a turn any more."""
        now = time.monotonic()
        if self.prompted_at is not None and now - self.prompted_at >= PROMPT_GUARD:
            self.prompted_at = None
        if self.command_at is not None and now - self.command_at >= PROMPT_GUARD:
            self.command_at = None


def remember(entry: SessionEntry, item: dict[str, Any]) -> None:
    """Keep an injection by its id, so its row or its absorption finds it again.

    The record lives on the session rather than the attachment, so a bridge
    that registers again still knows what it was sent (A51).
    """
    entry.sent[str(item["message_id"])] = item
    for key in list(entry.sent)[:-MAX_REMEMBERED]:
        entry.sent.pop(key, None)


def pending_item(
    text: str,
    request_id: str,
    source: str = "remote",
    uploads: list[dict[str, Any]] | None = None,
    written: list[attachments.Attachment] | None = None,
    mode: str = "auto",
) -> dict[str, Any]:
    """One held message: a queue entry that also carries its bubble's identity.

    The bubble is the app's request id (amendment A12), which is also the id
    the queue reports, so a message drawn on sending and shown again as queued
    and once more as delivered is one block throughout. `message_id` stays the
    channel's own: it names the injection, not the bubble. `source` is what the
    bubble says the message was: a person's, or the device's resume (A35).
    `attachments` keeps what the app sent until the CLI has the message, bytes
    or the names of uploads (A78), and `written` the files they became, which
    its words name (A49). `arrived`
    orders it against the person's prompts, `retries` counts its injections
    after the first that the CLI absorbed, and `mode` is how the app sent it,
    which decides how it goes in again (A51).
    """
    message_id = str(uuid.uuid4())
    block_id = request_id or str(uuid.uuid4())
    return {
        "id": block_id,
        "text": text,
        "ts": now_ms(),
        "attachments": list(uploads or []),
        "written": list(written or []),
        "message_id": message_id,
        "block_id": block_id,
        "arrived": time.monotonic(),
        "retries": 0,
        "source": source,
        "mode": mode,
    }


def approval_title(tool: str, preview: str, description: str, cwd: str) -> str:
    """Name the call from the relay's preview, falling back to its description.

    The preview is usually the tool input as JSON, which the ordinary tool
    titles understand; when it is plain text it is already the best summary
    there is.
    """
    parsed = as_object(preview)
    if parsed is not None:
        return tool_title(tool, parsed, cwd)
    for candidate in (preview, description):
        line = candidate.strip().splitlines()[0].strip() if candidate.strip() else ""
        if line:
            return line[:200]
    return tool


def previewed_input(preview: str) -> dict[str, Any]:
    """The tool input the relay's preview carries as JSON, or nothing."""
    return as_object(preview) or {}


def _same_cli(before: Attachment, attachment: Attachment) -> bool:
    """Whether two bridges belong to one CLI. The same pid with another start is a later process."""
    if attachment.pid <= 0 or before.pid != attachment.pid:
        return False
    was, now = before.started, attachment.started
    return was is None or now is None or was == now


def _asks_again(place: HookQuestion | None, hook: HookQuestion) -> bool:
    """Whether this hook asked the last client what the card it left is about (A86)."""
    return place is not None and place.away and bool(hook.id) and place.id == hook.id


def _sent_order(item: dict[str, Any]) -> tuple[int, float]:
    """Where a message stands in send order: its `ts`, which an edit keeps (A43),
    and within one millisecond, when the device took it."""
    return int(item["ts"]), float(item.get("arrived") or 0.0)


def _gone_past(item: dict[str, Any]) -> bool:
    """Whether a turn hook showed the CLI past this message long enough ago that
    its row, had it come, would have been read by now (A51)."""
    passed = item.get("passed_at")
    return passed is not None and time.monotonic() - float(passed) >= PASSED_GRACE


def _ended_as(approval: SharedApproval, failed: bool) -> str:
    """What to say an approval was answered, when only the call's own result tells.

    A plan has no allow or deny of its own to name, so it says only that the
    terminal answered (A11's reserved id).
    """
    return ELSEWHERE if approval.plan is not None else DENY if failed else ALLOW


def _halt_agents(state: SharedState, end: TurnEnd | None) -> None:
    """Let go the subagents a turn that ended this way took with it, as the transcript tells.

    The person's Escape aborts, without a `SubagentStop`, the subagents the turn
    was waiting for, which began after its last prompt or tool batch, and none
    of those that run in the background (`AgentsAtWork.abort`). The vendor's
    usage limit refuses every request, a background subagent's too (A35). An
    ordinary end stops none. It is the moment the transcript stops showing the
    turn that counts, and no later: the end stays on the transcript until the
    next turn begins. A prompt and its end can be read in one pass that never
    saw the turn running, so a prompt the hooks heard stands for it.
    """
    if end is None or not (state.running or state.prompted_at is not None):
        return
    if end.limit is not None:
        state.agents.clear()
    elif end.stop_reason == "interrupted":
        state.agents.abort(state.prompted_at)


def _one_line(text: str, limit: int) -> str:
    said = " ".join(text.split())
    return said if len(said) <= limit else said[: limit - 1] + "…"


def _defused(prompt: str) -> str:
    """The words with any channel tag in them made plain text."""
    return _CHANNEL_TAG.sub(r"&lt;\1\2", prompt)


def steer_context(prompts: list[tuple[str, str]]) -> str:
    """What a tool boundary hands the model: each message in the channel's own tag.

    The tag is the one the CLI wraps a channel message in, which the channel's
    instructions call the owner's words, and its id is what the transcript
    gives back. A tag inside the words is defused, so it cannot pose as one.
    """
    tags = "\n".join(
        f'<channel source="rc" origin="app" message_id="{message_id}">\n'
        f"{_defused(prompt)}\n</channel>"
        for message_id, prompt in prompts
    )
    return f"{STEER_LEAD}\n{tags}\n\n{STEER_TAIL}"


def steer_note(items: list[dict[str, Any]]) -> str:
    """The terminal's line for what went in: the words, never the files' paths."""
    lines = []
    for item in items:
        said = _one_line(str(item["text"]), NOTE_CHARS)
        files = len(item.get("written") or [])
        if not said:
            said = f"{files} file" if files == 1 else f"{files} files"
        lines.append(STEER_NOTE + said)
    return "\n".join(lines)


class TranscriptReader(Protocol):
    """What reads the transcripts of attached sessions: the mirror, in the daemon."""

    def read_soon(self) -> None: ...

    def settle_soon(self, session_id: str, delay: float) -> None: ...

    async def read_out(self, session_id: str) -> None: ...


@dataclass(slots=True)
class SharedSteering:
    """An attached session as the hub steers it (A51): `AttachmentSteering`'s shape.

    It steers only a CLI that runs the turn hooks, `PostToolBatch` among them
    (`runs_tool_batch`), and only while its turn is under way; anything else
    says no, and the hub sends the message as usual.
    """

    control: SharedControl
    entry: SessionEntry
    source: str

    @property
    def supports_steer(self) -> bool:
        state = self.entry.shared
        return state is not None and state.hooked and self.control.runs_tool_batch(state)

    async def steer(self, text: str, block_id: str | None = None) -> bool:
        return await self.steer_with_attachments(text, [], block_id)

    async def steer_with_attachments(
        self, text: str, attachments: list[dict[str, Any]], block_id: str | None = None
    ) -> bool:
        return await self.control.steer(self.entry, block_id or "", text, attachments, self.source)


class SharedControl:
    """Implements A10 section 6.3 for sessions with a live channel attachment."""

    def __init__(self, hub: SessionHub) -> None:
        self.hub = hub
        # Set by the mirror while it runs. Turn state and every confirmation
        # come from what it reads; on its own the hub has no reader at all.
        self.reader: TranscriptReader | None = None
        # A63: the CLI's usage-limit menu, and the clock its reset is read on,
        # which a test replaces.
        self.limits = LimitDialogs(self)
        self.clock: Callable[[], int] = now_ms
        self.commands = HeldCommands(self)

    # ------------------------------------------------------------- lifecycle

    async def registered(self, entry: SessionEntry, attachment: Attachment) -> None:
        previous = entry.shared
        if previous is not None and previous.attachment is not attachment:
            previous.attachment.detach()
        # Amendment A15: a terminal attached to it, so it is a live session again.
        await entry.channel.revive()
        same = previous is not None and _same_cli(previous.attachment, attachment)
        if previous is not None and previous.away and same:
            self._came_back(entry, previous, attachment)
            return
        state = SharedState(attachment=attachment)
        replaced: SharedState | None = None
        if previous is not None:
            # A51: the same session registering again keeps what it owes the CLI
            # and what the CLI said it holds: its process and its queue are the same.
            state.steers, state.handed = previous.steers, previous.handed
            state.held_by_cli, state.queue_seen_at = previous.held_by_cli, previous.queue_seen_at
            # A63: the account's limit resets when it resets, whichever CLI asks.
            state.limit_until_ms = previous.limit_until_ms
            if same:
                self._carry_work(previous, state)
            else:
                replaced = previous
        entry.shared = state
        if replaced is not None:
            await self._expire_prompts(entry, replaced)
        entry.holder_pid = attachment.pid or None
        entry.holder_identity = None
        entry.session.control = "shared"
        await entry.channel.emit("meta", control="shared")
        await self._settle(entry)
        await entry.channel.publish_summary()
        # Its transcript is looked for now, not at the next scan: turn state,
        # and every change typed into the terminal, are read from it, and the
        # state just shown is checked against it at once rather than at the scan.
        self.read_soon()
        if self.reader is not None:
            self.reader.settle_soon(entry.session.session_id, 0.0)

    def _came_back(self, entry: SessionEntry, state: SharedState, attachment: Attachment) -> None:
        """The CLI the last client was attached to has dialled this one: it goes on (A86).

        Nothing began and nothing ended, so nothing is said here. What the CLI has done since is in
        its transcript, whose next read says it, and then hands over what waited for the terminal.
        """
        state.attachment, state.away = attachment, False
        asyncio.get_running_loop().call_later(LATE_PROMPTS, state.all_asked)
        entry.holder_pid = attachment.pid
        self.limits.go_on(entry)
        if self.reader is not None:
            self.reader.settle_soon(entry.session.session_id, 0.0)

    async def ended_unheard(self, entry: SessionEntry) -> None:
        """The CLI ended, or went to another session, and no client was there to hear it (A86).

        Its transcript alone says how far it got, and is read to its end for that. The `Stop` that
        would close the last prompt its hooks reported is not to be waited for.
        """
        state = entry.shared
        if state is None:
            return
        state.prompted_at = state.command_at = None
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(LAST_ROWS):
                # The reader is there once the client has started.
                while self.reader is None and not self.hub.closing:
                    await asyncio.sleep(READER_POLL)
                if self.reader is not None:
                    await self.reader.read_out(entry.session.session_id)

    @staticmethod
    def _carry_work(previous: SharedState, state: SharedState) -> None:
        """What a CLI is doing, kept when its bridge registers again before the old one is gone.

        Starting over would show a turn under way as finished, with the "Turn
        finished" that goes with it, and as begun again at the next read, which
        can be ten seconds off. Only the same process has the same work: the
        turn, the subagents and the tasks it left running, and the prompts it
        still waits on, which must stay answerable from the apps that show them,
        its usage-limit menu among them (A63). It has the same prompt box too, with
        whatever the device left in it.
        """
        state.hooked, state.running = previous.hooked, previous.running
        state.working, state.subagents = previous.working, previous.subagents
        state.prompted_at, state.command_at = previous.prompted_at, previous.command_at
        state.background, state.background_at = previous.background, previous.background_at
        state.agents = previous.agents
        state.approvals, state.by_channel = previous.approvals, previous.by_channel
        state.question = previous.question
        state.limit, state.limit_seen = previous.limit, previous.limit_seen
        state.limit_ended = previous.limit_ended
        state.own_word = previous.own_word
        state.effort_ahead = previous.effort_ahead
        state.echo, state.asked_until = previous.echo, previous.asked_until
        state.unconfirmed = previous.unconfirmed

    async def closed(self, entry: SessionEntry, attachment: Attachment, control: str) -> None:
        """Detach and hand the session back to the terminal, or to nobody."""
        state = entry.shared
        if state is None or state.attachment is not attachment:
            return
        entry.shared = None
        await self._expire_prompts(entry, state)
        entry.session.control = control  # type: ignore[assignment]
        await entry.channel.emit("meta", control=control)
        if entry.session.turn is not None:
            await self._end_turn(entry, TurnEnd("stopped"))
        await entry.channel.set_state("readonly" if control == "terminal" else "idle")
        # A51: a message handed to the model, or written for the next turn, is
        # drawn even if its row is never read now; a steer the CLI never got
        # waits with the held messages.
        unshown = [item for item in entry.sent.values() if item.pop("at_stop", False)]
        for item in [*state.handed.values(), *unshown]:
            await self._emit_message(entry, item, "delivered")
        state.handed.clear()
        for item in state.steers:
            hold(entry.queue, item, int(item["ts"]))
        state.steers.clear()
        if entry.queue:
            # The held messages survive the detachment and go out through the
            # ordinary resume path the next time the session is sent to. Their
            # files do not: whatever delivers them writes them again (A49).
            for item in entry.queue:
                await release(item)
            await entry.channel.publish_queue(self.hub.queue_snapshot(entry))
        await entry.channel.publish_summary()
        if control != "terminal":
            entry.let_go_at = entry.session.updated_at

    async def leave(self, entry: SessionEntry, *, kept: bool) -> None:
        """The daemon is stopping: let go of the bridge, whose CLI goes on.

        `kept` says that the next daemon was left the session as it is (A86), so nothing of it
        ends here. Otherwise the turn stays as the apps show it, for the next daemon to derive
        again, and what the device was relaying ends: the prompts, which nothing can answer any
        more, and the messages steered into the turn (A51).
        """
        state = entry.shared
        if state is None:
            return
        if kept:
            self.limits.drop(state)
        else:
            await self._expire_prompts(entry, state)
            await self._settle(entry)
            for item in state.steers:
                await forget(item)
        state.attachment.detach()
        entry.shared = None

    async def _expire_prompts(self, entry: SessionEntry, state: SharedState) -> None:
        """Nobody can answer what a CLI that is gone, or replaced, was waiting on."""
        approvals = list(state.approvals.values())
        state.approvals.clear()
        state.by_channel.clear()
        self._drop_typed(state)
        self.commands.forget_terminal(entry)
        for approval in approvals:
            await self._emit_approval(entry, approval, status="expired")
        await self._expire_question(entry, state)
        await self.limits.expire(entry, state)

    async def ended(self, entry: SessionEntry) -> None:
        """An app's close ended the CLI (A61): what it asked expires, the rest goes quietly."""
        state = entry.shared
        if state is not None:
            await self._expire_prompts(entry, state)
        await self.forget(entry)

    async def forget(self, entry: SessionEntry) -> None:
        """Drop the attachment without publishing: the session itself is going.

        A hook waiting on a question would otherwise sit there until Claude Code
        times it out, a day later, holding a process for a session nobody can
        see any more.
        """
        state, entry.shared = entry.shared, None
        if state is None:
            return
        if state.question is not None:
            await state.question.hook.answer(None)
            state.question = None
        self._drop_typed(state)
        self.limits.drop(state)
        for item in state.steers:
            await release(item)
        state.attachment.detach()

    # ------------------------------------------------------------ transcript

    async def tick(
        self,
        entry: SessionEntry,
        running: bool,
        trigger: str = "terminal",
        end: TurnEnd | None = None,
        working: bool = False,
    ) -> None:
        """Called after every transcript read: turn state as the rows tell it.

        `running` is the CLI's own turn and `working` its subagents too (A51).
        `trigger` is what the rows just read say started the turn: the person
        at the keyboard, or another agent whose message the CLI filed as a user
        turn (amendment A30). An injection of our own names itself when it goes
        out and is still in flight here, which is what `waiting` protects.
        `end` is how those rows say the turn ended: `completed` unless the
        person interrupted it (amendment A32) or a request to the API failed,
        which at the vendor's usage limit (A35) is a stop that may leave the
        CLI at its menu (A63); the rows say so on every read until the next
        turn, and it counts once. A held message is handed over by the hub's
        drain task, never from here: a settings change being typed holds the
        session's lock until this reader confirms it (A40).
        """
        state = entry.shared
        if state is None:
            return
        state.working = working
        if running:
            state.may_type_again()
        if running and not state.running and not state.waiting:
            state.trigger = "remote" if state.asked else trigger
            state.asked_until = 0.0
        began = running and not state.running
        if not running:
            # How the turn ended is judged by its own state, before that is let go.
            _halt_agents(state, end)
            state.lapse_prompt()
            state.effort_ahead = None
        state.running = running
        await self._recover_handed(entry, state)
        await self._recover_at_stop(entry, state)
        if began:
            if state.echo is not None:
                state.echo.passed = True
            await self.limits.moved_on(entry)
        await self._settle(entry, end)
        # After the turn has ended with it, so the stop is the turn's (A35) before it is the menu's.
        limit = end.limit if end is not None else None
        if limit is not None and limit is not state.limit_seen:
            state.limit_seen = limit
            await self.limits.stopped(entry, limit)
        await self.commands.lapse(entry, state)
        if not self.deliverable(state):
            self.commands.pause(entry)
        elif entry.queue or state.steers:
            self.hub.schedule_drain(entry)

    def turn_read(self, entry: SessionEntry) -> None:
        """Rows that begin a turn were read: the tasks the last client counted are let go of (A86).

        The CLI wakes for the end of a background task, and its hook says so (`_prompted`). Nobody
        heard that one while no client ran. A count of this client's own stays: it may be from the
        `Stop` of the very turn that was read.
        """
        state = entry.shared
        if state is not None and state.background_at <= self.hub.carry_over.taken_up_at:
            state.background = 0

    async def _settle(self, entry: SessionEntry, end: TurnEnd | None = None) -> None:
        """Reconcile turn, state and prompts with what the transcript says.

        An injection counts as busy before its row appears, so the apps see the
        turn start at once instead of at the next transcript read; subagents
        still at work keep the turn open for the apps, though not for the
        CLI (A51). Something waiting on the person outranks a running turn,
        and an approval outranks a question: it blocks the work the question
        was asked about. A turn that is over ends as `end` says, which only a
        transcript read has anything to say about. The usage-limit menu comes
        after a turn, never in one: the turn ends as the limit stopped it, and
        the session then waits on the person (A63).
        """
        state = entry.shared
        if state is None:
            return
        # A63: a CLI at its usage-limit menu waits on the person, whatever it holds behind it.
        asks = state.limit is not None and state.limit.asks and not state.running
        busy = state.shown_busy and not asks
        if busy and entry.session.turn is None:
            await entry.channel.begin_turn(state.trigger)
        if state.approvals:
            await entry.channel.set_state("needs_approval")
        elif state.question is not None:
            await entry.channel.set_state("needs_input")
        elif busy:
            await entry.channel.set_state("running")
        else:
            await self._end_turn(entry, end or TurnEnd(), asks=asks)

    async def _end_turn(self, entry: SessionEntry, end: TurnEnd, asks: bool = False) -> None:
        """End the turn, if one is open, and say what the session does now: `asks` the person.

        A usage limit ends one turn, however often the transcript reports it.
        """
        turn, state, limit = entry.session.turn, entry.shared, end.limit
        if turn is not None:
            if state is not None and limit is not None:
                limit = limit if limit is not state.limit_ended else None
                state.limit_ended = end.limit
            took = max(0, now_ms() - int(turn.get("started_at") or now_ms()))
            await entry.channel.end_turn(end.stop_reason, took, limit=limit, typed=end.typed)
        if asks:
            await entry.channel.set_state("needs_input")
        elif turn is None:
            await entry.channel.set_state("idle")

    async def echo_delivered(self, entry: SessionEntry, message_id: str) -> None:
        """The injected row reached the transcript: the CLI has the message.

        A message written at a turn's end is drawn only now, after the turn it
        followed, which ends here for the apps if no read had ended it yet; it
        starts a turn of its own (A51). So is one drawn as absorbed before it
        went in again; a second row for a message the CLI took draws nothing.
        The CLI has the words now, and the files they name are on disk, so the
        bytes the app sent are not needed again; only their count is kept (A49).
        """
        state = entry.shared
        if state is not None:
            if state.inflight == message_id:
                state.inflight = None
                state.inflight_at_stop = False
            state.held_by_cli.pop(message_id, None)
            # A63: the CLI ran a message, so no menu of its own is up any more.
            await self.limits.moved_on(entry)
        await self._took_after_all(entry, message_id)
        item = entry.sent.get(message_id)
        if item is None:
            return
        item.pop("at_stop", None)
        item["taken"] = True
        if item.get("shown") != "delivered" and state is not None:
            ended, state.turn_at_stop = state.turn_at_stop, None
            if ended is not None and entry.session.turn is ended:
                await self._end_turn(entry, TurnEnd())
            await self._emit_message(entry, item, "delivered")
            state.trigger = str(item.get("source") or "remote")
            state.running = True
            await self._settle(entry)
        item["attachments"] = attachments.wire_attachments(item.get("written") or [])

    async def _took_after_all(self, entry: SessionEntry, message_id: str) -> None:
        """A message given up for lost reached the CLI after all: its copy goes (A51).

        A copy still waiting to go in again is taken out of the queue or the
        steers. One already handed to the model at a tool boundary cannot be
        taken back, nor one written into the channel, and the model reads the
        words twice; either way the bubble says delivered once, the written
        copy's own row drawing it, and nothing counts or goes in again.
        """
        written = entry.sent.get(message_id)
        if written is not None and written.pop("lost", False):
            written.pop("at_stop", None)
            written["taken"] = True
            return
        state = entry.shared
        handed = state.handed.get(message_id) if state is not None else None
        if state is not None and handed is not None and handed.get("lost"):
            del state.handed[message_id]
            remember(entry, handed)
            await self._taken(entry, handed)
            return
        holders = [entry.queue, *([state.steers] if state is not None else [])]
        for holder in holders:
            copy = next(
                (item for item in holder if item.get("lost") and item["message_id"] == message_id),
                None,
            )
            if copy is None:
                continue
            holder.remove(copy)
            remember(entry, copy)
            await self._taken(entry, copy)
            if holder is entry.queue:
                await entry.channel.publish_queue(self.hub.queue_snapshot(entry))
            return

    async def _taken(self, entry: SessionEntry, item: dict[str, Any]) -> None:
        """The CLI took this message as one: its bubble says so once, and it never goes in again."""
        item.pop("lost", None)
        item["taken"] = True
        if item.get("shown") != "delivered":
            await self._emit_message(entry, item, "delivered")

    async def echo_queued(self, entry: SessionEntry, message_id: str) -> None:
        """The CLI queued an injection it has not started: it waits on the CLI (A51).

        One written into what the device took for an idle CLI says something
        holds the CLI's prompt, which may be its usage-limit menu (A63).
        """
        state = entry.shared
        item = entry.sent.get(message_id)
        if state is None or item is None:
            return
        state.held_by_cli[message_id] = None
        state.queue_seen_at = time.monotonic()
        for stale in list(state.held_by_cli)[:-MAX_HELD_BY_CLI]:
            state.held_by_cli.pop(stale, None)
        if not item.get("at_stop"):
            await self.limits.blocked(entry)

    async def queue_moved(self, entry: SessionEntry) -> None:
        """The transcript shows the CLI's queue or conversation moving (A51)."""
        state = entry.shared
        if state is not None:
            state.queue_seen_at = time.monotonic()

    async def echo_absorbed(self, entry: SessionEntry, message_id: str) -> None:
        """The CLI took the injection as mid-turn data; it goes in again (A51).

        One written at a turn's end and absorbed all the same was overtaken by
        a turn that went on, by somebody's own `Stop` hook for one, which is
        nothing the message did: that does not count against its re-sends. A
        message the CLI already took as one, a copy's twin, is only forgotten.
        """
        item = self._let_go(entry, message_id)
        if item is not None and not item.get("taken"):
            await self._put_back(entry, item, counted=not item.get("at_stop"))

    async def echo_dropped(self, entry: SessionEntry, message_id: str) -> None:
        """The CLI removed a queued injection without running it; it goes in again (A51).

        Losing a message is worse than sending it twice, so it is re-sent, and
        that counts against its re-sends; if it reaches the CLI after all, as a
        prompt or a row of its own, the copy is withdrawn (`_took_after_all`).
        """
        item = self._let_go(entry, message_id)
        if item is not None and not item.get("taken"):
            await self._lost(entry, item)

    async def echo_pulled(self, entry: SessionEntry, message_id: str) -> None:
        """The person pulled a queued injection back into the input box to edit (A51).

        It is theirs to send now: the CLI no longer holds it, nothing is sent
        again and its bubble stays as it is; if it reaches the model after
        all, its row or its prompt says delivered as usual. One written at a
        turn's end that the person then deletes is never drawn, and no error
        says so: what they do with words they took back is theirs.
        """
        state = entry.shared
        if state is None:
            return
        if state.inflight == message_id:
            state.inflight = None
            state.inflight_at_stop = False
        state.held_by_cli.pop(message_id, None)
        item = entry.sent.get(message_id)
        if item is not None:
            item.pop("at_stop", None)

    async def _lost(self, entry: SessionEntry, item: dict[str, Any]) -> None:
        """A message the CLI let go goes in again, counted, ready to be withdrawn."""
        item.pop("at_stop", None)
        item["lost"] = True
        await self._put_back(entry, item, counted=True)

    async def _recover_at_stop(self, entry: SessionEntry, state: SharedState) -> None:
        """A message written at a turn's end that the CLI went past goes in again (A51).

        Only evidence makes it lost, never the time gone by: a turn hook that
        ran after it was written while neither its row nor the CLI's queue
        showed it (`_passed`), and `PASSED_GRACE` for the transcript to catch
        up. It is then sent again, counted, as a removed one is. One the CLI
        says it holds is never judged here: only its removal or its absorption
        says what became of it.
        """
        for message_id, item in list(entry.sent.items()):
            if not item.get("at_stop") or message_id in state.held_by_cli or not _gone_past(item):
                continue
            lost = self._let_go(entry, message_id)
            if lost is not None and not lost.get("taken"):
                log.warning("a message written at a turn's end never showed in the transcript")
                await self._lost(entry, lost)

    @staticmethod
    def _let_go(entry: SessionEntry, message_id: str) -> dict[str, Any] | None:
        """Forget an injection as in flight or held, and hand back what it was."""
        state = entry.shared
        if state is not None:
            if state.inflight == message_id:
                state.inflight = None
                state.inflight_at_stop = False
            state.held_by_cli.pop(message_id, None)
        return entry.sent.pop(message_id, None)

    async def _put_back(self, entry: SessionEntry, item: dict[str, Any], counted: bool) -> None:
        """Put a message the CLI did not take as one back in line, or give it up.

        A bubble already drawn becomes `absorbed` ("will be re-sent"). When the
        session steers, a message written at a turn's end and absorbed because
        that turn went on — somebody's own `Stop` hook sent it on, so it had not
        ended — goes back into it at its next batch of tool calls whatever its
        mode, uncounted; so does any other sent with `mode: "auto"`, counted.
        The resume prompt of A35 never steers. The rest go back into the queue
        under their own `ts`, so an older one sent back meanwhile stays in
        front (A43), and in again at the next turn's end. Counted re-sends stop
        at three, uncounted ones at ten; past either, a message is an error
        under the bubble's own block id, which the apps put in the bubble's
        place: nothing delivered it (A51).
        """
        at_stop = bool(item.pop("at_stop", False))
        item.pop("passed_at", None)
        if item.get("shown"):
            await self._emit_message(entry, item, "absorbed")
        state = entry.shared
        steerable = (
            state is not None
            and state.hooked
            and self.runs_tool_batch(state)
            and item.get("source") != "resume"
        )
        free = at_stop and not counted
        if not (free and steerable):
            key, limit = (
                ("free_retries", MAX_FREE_REDELIVERIES) if free else ("retries", MAX_REDELIVERIES)
            )
            tries = int(item.get(key) or 0)
            if tries >= limit:
                await self._give_up(entry, item, tries + 1)
                return
            item[key] = tries + 1
        if state is not None and steerable and (free or item.get("mode") == "auto"):
            state.steers.append(item)
            return
        hold(entry.queue, item, int(item["ts"]))
        await entry.channel.publish_queue(self.hub.queue_snapshot(entry))

    @staticmethod
    async def _give_up(entry: SessionEntry, item: dict[str, Any], tries: int) -> None:
        """No more re-sends: an error in the bubble's place, under its block id (A51)."""
        await release(item)
        quote = _one_line(str(item["text"]), QUOTE_CHARS)
        await entry.channel.error(
            f'The terminal did not take "{quote}" as a message after {tries} tries; send it again.',
            code="conflict",
            block_id=str(item["block_id"]),
        )

    async def steer_delivered(self, entry: SessionEntry, message_ids: list[str]) -> None:
        """The transcript shows the model got these steered messages: their bubbles (A51).

        They are drawn here, not when the hook handed them over, so they take
        their place beside whatever the CLI folded into the turn at the same
        boundary in the order the model reads them. One given up for lost and
        sent again meanwhile reached the model after all: its copy goes as
        `_took_after_all` says, and the bubble is drawn now.
        """
        state = entry.shared
        if state is None:
            return
        for message_id in message_ids:
            item = state.handed.pop(message_id, None)
            if item is None:
                await self._took_after_all(entry, message_id)
                item = entry.sent.get(message_id)
                if item is None or not item.get("taken"):
                    continue
            await self._taken(entry, item)
            item["attachments"] = attachments.wire_attachments(item.get("written") or [])

    async def _recover_handed(self, entry: SessionEntry, state: SharedState) -> None:
        """A message handed over at a tool boundary whose row never came goes in again.

        Only once a turn hook showed the CLI past that boundary and the
        transcript has had `PASSED_GRACE` to show the row (`_passed`); it then
        counts, as a removed message does, and its copy is withdrawn should
        the row come after all (A51).
        """
        for message_id, item in list(state.handed.items()):
            if not _gone_past(item):
                continue
            state.handed.pop(message_id, None)
            log.warning("a message handed to the model never showed in the transcript")
            await self._lost(entry, item)

    async def tool_finished(
        self, entry: SessionEntry, tool: str, failed: bool, tool_input: Any = None
    ) -> None:
        """A tool of the main thread ran or was refused, so its prompt was answered in the terminal.

        With subagents about, a prompt of the same tool may be theirs, so only
        one that shows this call's own input is closed (`answered_by_result`).
        """
        state = entry.shared
        if state is None:
            return
        subagents = state.agents.running or state.subagents
        approval = answered_by_result(state.approvals.values(), tool, tool_input, subagents)
        if approval is None:
            if state.ended_calls is not None:
                state.ended_calls.append(Call("", tool, needles_of(tool_input)))
            return
        self._forget(state, approval.request_id)
        await self._resolve(entry, approval, _ended_as(approval, failed), "terminal")

    def calls_wanted(self, entry: SessionEntry) -> float | None:
        """When the oldest prompt a subagent's call may be behind was raised (wall clock), if any.

        It is what the mirror reads the subagents' transcripts for, and it reads
        them only while there is one: nothing else needs what they ran.
        """
        state = entry.shared
        if state is None:
            return None
        raised = [approval.raised for approval in state.approvals.values()]
        if state.question is not None:
            raised.append(state.question.raised)
        return min(raised, default=None)

    async def calls_seen(
        self, entry: SessionEntry, calls: Mapping[str, Call], rivals: Mapping[str, Call]
    ) -> None:
        """The subagents' tool calls as their transcripts show them now (`prompt_calls.py`).

        A prompt is paired with the call it waits on, and ends with it: the
        person answered in the terminal, which only that call's result row says
        for a subagent's tool, as the main transcript's rows say it for the main
        thread's. `rivals` are the main thread's calls, which a prompt may be
        about as well. A prompt that fits no call for certain stays as it is.
        """
        state = entry.shared
        if state is None:
            return
        for approval in list(state.approvals.values()):
            call = calls.get(approval.call) if approval.call else None
            if call is None:
                continue
            if contested_approval(approval, calls, rivals):
                approval.call = None
            elif call.closed:
                self._forget(state, approval.request_id)
                await self._resolve(entry, approval, _ended_as(approval, call.failed), "terminal")
        await self._question_seen(entry, calls, rivals)
        state = entry.shared
        if state is None:
            return
        taken = {approval.call for approval in state.approvals.values() if approval.call}
        question = state.question
        if question is not None and question.call:
            taken.add(question.call)
        pending = [approval for approval in state.approvals.values() if approval.call is None]
        bind_approvals(pending, calls, rivals, taken)
        if question is not None and question.call is None:
            bind_question(question, calls, rivals, taken, QUESTION_TOOL)

    async def _question_seen(
        self, entry: SessionEntry, calls: Mapping[str, Call], rivals: Mapping[str, Call]
    ) -> None:
        """The same for the question the CLI has open: its call's end is its answer."""
        state = entry.shared
        question = state.question if state is not None else None
        call = calls.get(question.call) if question is not None and question.call else None
        if question is None or call is None:
            return
        if contested_question(question, calls, rivals, QUESTION_TOOL):
            question.call = None
        elif call.closed:
            await self.question_answered(entry, call.answers, question.call)

    def _look_soon(self, entry: SessionEntry) -> None:
        """A prompt was raised: the subagents' transcripts are looked at in a moment."""
        if self.reader is not None:
            self.reader.settle_soon(entry.session.session_id, CALL_LOOK)

    # ----------------------------------------------------------- turn hooks

    async def turn_hook(self, entry: SessionEntry, hook: TurnHook) -> dict[str, str]:
        """One of the CLI's turn hooks (A51): what it reports, and what goes back.

        A prompt is answered at once. A batch of tool calls and a turn's end
        with something to deliver take the session's lock, as a send does, so a
        message is never handed over twice. The hook sends its deadline: what
        cannot be done while the answer can still reach it is not begun, and
        the next boundary, or the transcript's turn end, delivers instead. A
        CLI started without the batch hook delivers nothing at `Stop` either:
        the transcript's turn end does, as A19 has it.
        """
        state = entry.shared
        if state is None:
            return {}
        state.hooked = True
        if hook.event in AGENT_EVENTS:
            await self._subagent(entry, state, hook)
            return {}
        if hook.event == LIMIT_EVENT:
            # Not a step past anything written or handed over: a turn the limit stopped makes
            # no message lost, and nothing is sent again for it (A63).
            await self._stopped_at_limit(entry, hook)
            return {}
        self._passed(entry, state, hook)
        if hook.event == "prompt":
            await self._prompted(entry, state, hook)
            return {}
        deadline = hook.deadline or time.time() + HOOK_FALLBACK_BUDGET
        if hook.event == "stop":
            self._turn_over(state, hook)
            if self.reader is not None:
                self.reader.settle_soon(entry.session.session_id, STOP_SETTLE)
            if not self.runs_tool_batch(state) or not self._owes_turn_end(entry, state):
                return {}
        wait = min(HOOK_LOCK_TIMEOUT, deadline - REPLY_MARGIN - time.time())
        if wait <= 0:
            return {}
        try:
            await asyncio.wait_for(entry.lock.acquire(), wait)
        except TimeoutError:
            return {}
        try:
            if entry.shared is not state:
                return {}
            if hook.event == "batch":
                return await self._tool_boundary(entry, state, deadline)
            await self._turn_end(entry, state, deadline)
            return {}
        finally:
            entry.lock.release()

    def _passed(self, entry: SessionEntry, state: SharedState, hook: TurnHook) -> None:
        """A turn hook ran: the CLI is past what it was written or handed before (A51).

        That is the evidence a message whose row has not shown may be lost
        (`_recover_at_stop`, `_recover_handed`); the time gone by is not, since
        somebody's own slow `Stop` hook holds the CLI with the message unread
        and runs no other hook meanwhile. The prompt that is the message itself
        is its arrival, not a step past it, and one the CLI says it holds waits
        on the CLI. The transcript is read now, and the turn's state reported
        again once it has had `PASSED_GRACE` to show what it lagged behind.
        """
        named = hook.message_id if hook.event == "prompt" else ""
        written = [
            item
            for message_id, item in entry.sent.items()
            if item.get("at_stop") and message_id not in state.held_by_cli
        ]
        now = time.monotonic()
        passed = False
        for item in [*written, *state.handed.values()]:
            if item["message_id"] != named and "passed_at" not in item:
                item["passed_at"] = now
                passed = True
        if passed and self.reader is not None:
            self.reader.read_soon()
            self.reader.settle_soon(entry.session.session_id, PASSED_GRACE)

    async def _prompted(self, entry: SessionEntry, state: SharedState, hook: TurnHook) -> None:
        """A prompt went into the CLI: a turn starts, or the person queued one behind it.

        Our own injection taken as a prompt is no longer held by the CLI. A
        slash command may start a turn — a skill, a command of the person's —
        or only open a dialog, so it holds injecting back for a moment and
        shows nothing until the transcript says which. A prompt that starts a
        turn is how the CLI wakes for the end of a background task, among
        other things, and that turn's `Stop` counts the tasks afresh: what the
        last one counted is let go, so a turn the person interrupts, which
        runs no `Stop`, cannot leave the session working on a count nobody
        renewed. The subagents the hooks named are the CLI's own account of
        what runs, and stay.
        """
        now = time.monotonic()
        state.may_type_again()
        # A63: a CLI that takes a prompt has no menu up, and is past the limit.
        await self.limits.moved_on(entry)
        if hook.prompt_kind == "ours" and hook.message_id:
            state.held_by_cli.pop(hook.message_id, None)
            state.queue_seen_at = now
            await self._took_after_all(entry, hook.message_id)
        if not state.busy:
            state.trigger = PROMPT_TRIGGERS.get(hook.prompt_kind, state.trigger)
        if hook.prompt_kind == "command":
            if state.asked:
                state.trigger = "remote"
            state.command_at = now
            return
        state.asked_until = 0.0
        state.prompted_at = now
        state.background = 0
        await self._settle(entry)

    async def _stopped_at_limit(self, entry: SessionEntry, hook: TurnHook) -> None:
        """The main thread's `StopFailure` at the usage limit: the turn is over (A63).

        How it ended is the transcript's to say, with the window and the reset,
        so the turn stays as it is until its 429 row, which is read now; the
        CLI may have put its menu up, which is looked for meanwhile.
        """
        await self.limits.hooked(entry, hook.said)
        self.read_soon()

    def runs_tool_batch(self, state: SharedState) -> bool:
        """Whether this CLI was started with the `PostToolBatch` hook (A51).

        The terminal proxy picked its settings file by the version of the CLI
        it started and said so; a CLI with no proxy got the file without it.
        """
        link = self.hub.ptys.get(state.attachment.pid)
        return link is not None and link.tool_batch

    def _owes_turn_end(self, entry: SessionEntry, state: SharedState) -> bool:
        """Whether a turn's end has anything to write: a steer, or a held message.

        Nothing is, while the usage limit holds what waits (A63).
        """
        if state.question is not None or state.busy_typing or state.away:
            return False
        if self.limit_holds(state) or self.waiting_for_reset(state):
            return False
        return bool(state.steers or entry.queue)

    # ---------------------------------------------------------- usage limit

    @staticmethod
    def limit_holds(state: SharedState) -> bool:
        """Whether the usage-limit menu holds messages back: driven, or looked for after a stop."""
        return state.limit is not None and state.limit.holds

    @staticmethod
    def at_limit_menu(entry: SessionEntry) -> bool:
        """Whether the usage-limit menu, read as such, is all the session waits on (A63).

        No turn is open then, and no approval or question is up beside the menu's own card.
        """
        state = entry.shared
        if state is None or state.limit is None or state.limit.mode is not Mode.DRIVEN:
            return False
        return entry.session.turn is None and not state.busy and not state.asking

    def waiting_for_reset(self, state: SharedState) -> bool:
        """Whether the usage limit that stopped the CLI has not reset a minute ago yet (A63)."""
        until = state.limit_until_ms
        return until is not None and self.clock() < until + RESET_LEAD_MS

    def deliverable(self, state: SharedState) -> bool:
        """Whether a message can go in now: an idle CLI, and no limit it would stop at again.

        One is not idle at a command an app sent, though no turn shows it: `/compact` takes
        minutes (A85). Nor can anything go in while the CLI's bridge has still to dial (A86).
        """
        if state.away or state.commanding:
            return False
        return state.injectable and not self.waiting_for_reset(state)

    def resumes_after_limit(self) -> bool:
        """The account's `resume_after_limit` (A35): "Wait here" is picked for the person (A63)."""
        return self.hub.resumes.enabled

    async def own_continue(self, entry: SessionEntry, word: OwnContinue) -> None:
        """The CLI said whether it goes on by itself after the reset, or why it does not (A63).

        That it does is taken from one that can (2.1.234 and later) alone; a
        version the device cannot read keeps the resume. It may say either
        before the row of the stop is read. The turn is open then, and its end
        schedules a resume or does not; after it, the word itself does.
        """
        state = entry.shared
        if state is None:
            return
        goes_on = word is OwnContinue.GOES_ON
        if goes_on and not continues_after_limit(state.attachment.claude_version):
            return
        over = entry.session.turn is None
        state.own_word = word if goes_on or not over else None
        if goes_on:
            await self.hub.resumes.continues_itself(entry.session.session_id)
        elif word is OwnContinue.CALLED_OFF:
            await self.hub.resumes.called_off(entry.session.session_id)
        elif word is OwnContinue.GAVE_UP and over:
            await self.hub.resumes.ours_again(entry)

    def claim_menu_rows(self, entry: SessionEntry, seconds: float) -> None:
        """Take the rows the usage-limit menu leaves for a while as the device's key's (A63)."""
        state = entry.shared
        if state is not None:
            state.menu_rows_until = time.monotonic() + seconds

    async def hold_steers(self, entry: SessionEntry) -> None:
        """What was steered into the turn the limit stopped waits in the queue, where it shows."""
        state = entry.shared
        if state is None or not state.steers:
            return
        for item in state.steers:
            hold(entry.queue, item, int(item["ts"]))
        state.steers.clear()
        await entry.channel.publish_queue(self.hub.queue_snapshot(entry))

    async def limit_changed(self, entry: SessionEntry) -> None:
        """The menu came, went or changed: the session says so, and what it held may go."""
        state = entry.shared
        if state is None:
            return
        await self._settle(entry)
        if self.deliverable(state) and (entry.queue or state.steers):
            self.hub.schedule_drain(entry)

    async def _tool_boundary(
        self, entry: SessionEntry, state: SharedState, deadline: float
    ) -> dict[str, str]:
        """Hand the model everything steered into this turn, in the order it was sent.

        A prompt the person queued in the terminal is folded in at the same
        boundary, and where the model reads it beside a hook's context depends
        on the CLI, not on when it was typed: holding a steer back for the next
        boundary would only delay it. The bubbles wait for the transcript,
        which tells that order (`steer_delivered`). Messages whose files took
        the hook past its deadline stay steers for the next boundary. A batch
        is a turn under way, however it began.
        """
        state.prompted_at = time.monotonic()
        prompts: list[tuple[str, str]] = []
        handed: list[dict[str, Any]] = []
        for item in list(state.steers):
            written = await self._files(entry, item)
            if written is None:
                continue
            words = attachments.describe(str(item["text"]), written)
            prompts.append((str(item["message_id"]), words))
            handed.append(item)
        if not prompts or time.time() > deadline - REPLY_MARGIN:
            return {}
        for item in handed:
            state.steers.remove(item)
            state.handed[str(item["message_id"])] = item
        return {"context": steer_context(prompts), "system_message": steer_note(handed)}

    async def _subagent(self, entry: SessionEntry, state: SharedState, hook: TurnHook) -> None:
        """A subagent began or ended, as its hooks say.

        One that ended is followed, a moment later, by the prompt the CLI wakes
        with when nothing else is running, so the session is looked at again
        once `AGENT_HANDOFF` has gone by and no prompt came. The end of one
        never heard starting changes nothing, not even the turn's own end,
        which waits for the transcript.
        """
        if hook.event == "agent_start":
            state.agents.start(hook.agent_id)
        else:
            if not state.agents.stop(hook.agent_id):
                return
            if self.reader is not None:
                self.reader.settle_soon(entry.session.session_id, AGENT_HANDOFF)
        log.info("subagent hook", event=hook.event, at_work=len(state.agents.seen))
        await self._settle(entry)

    @staticmethod
    def note_subagents(entry: SessionEntry, working: bool) -> None:
        """What the subagents' transcripts show, as of this read: one at work, or none."""
        if entry.shared is not None:
            entry.shared.subagents = working

    async def agents_alive(self, entry: SessionEntry, written: Mapping[str, float]) -> None:
        """Subagent transcripts were last written at these times: signs of life.

        A session shown as idle because its subagents were let go for their
        silence is shown as working again at once, not at the next read.
        """
        state = entry.shared
        if state is None:
            return
        was_running = state.agents.running
        for agent_id, wall_time in written.items():
            state.agents.touch(agent_id, wall_time)
        if state.agents.running and not was_running:
            await self._settle(entry)

    def agents_over(self, entry: SessionEntry, ended: Iterable[str]) -> None:
        """These subagents ended while no client was there to hear of it (A86)."""
        state = entry.shared
        if state is None or not [name for name in ended if state.agents.stop(name)]:
            return
        if self.reader is not None:
            self.reader.settle_soon(entry.session.session_id, AGENT_HANDOFF)

    @staticmethod
    def _turn_over(state: SharedState, hook: TurnHook) -> None:
        """The CLI says its turn is over, for injecting; the apps hear it from the transcript.

        Ending the turn here would end it too early: somebody's own `Stop` hook
        can send it on, and only the transcript says how it ended (A32, A35).
        The tasks it leaves running replace what the last `Stop` counted, and
        keep the apps' turn open when there are any. A task list that holds no
        agent at all clears the subagents whose end was never heard.
        """
        state.prompted_at = None
        state.command_at = None
        state.running = False
        state.background = hook.background
        state.background_at = time.monotonic()
        if hook.listed_agents == 0:
            if state.agents.seen:
                log.info("a Stop listed no agent", let_go=len(state.agents.seen))
            state.agents.clear()

    async def _turn_end(self, entry: SessionEntry, state: SharedState, deadline: float) -> None:
        """Write what waits for this turn's end into the channel before the CLI idles.

        The `Stop` hook holds the CLI until the bridge has written it, so the
        CLI starts it as the next turn, never folded into the one ending, and
        it is drawn when that turn starts (`echo_delivered`).
        """
        items, took = self._turn_end_batch(entry, state)
        if not items:
            return
        state.stopping = True
        state.turn_at_stop = entry.session.turn
        try:
            written = await self._deliver(entry, items, took, at_stop=True)
            budget = min(STOP_WRITE_TIMEOUT, deadline - REPLY_MARGIN - time.time())
            if written and budget > 0:
                await state.attachment.landed(written, budget)
        finally:
            state.stopping = False

    @staticmethod
    def _turn_end_batch(
        entry: SessionEntry, state: SharedState
    ) -> tuple[list[dict[str, Any]], bool]:
        """What goes in at a turn's end, oldest first, and whether the queue gave any.

        Every steer the turn had no boundary left for goes, and with them the
        oldest held message when it was sent before them; with no steers, the
        oldest held message alone, one per turn's end (A19, A43). A held command
        is none of it, nor is what stands behind it (A85).
        """
        steers = sorted(state.steers, key=_sent_order)
        state.steers.clear()
        head = next_message(entry.queue)
        take = head is not None and (not steers or _sent_order(head) < _sent_order(steers[0]))
        if head is not None and take:
            entry.queue.pop(0)
            steers.insert(0, head)
        return steers, take

    # ----------------------------------------------------------------- input

    async def send(
        self,
        entry: SessionEntry,
        request_id: str,
        text: str,
        uploads: list[dict[str, Any]],
        source: str = "remote",
        queue_ts: int | None = None,
        mode: str = "auto",
        answer: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Inject a message now, or hold it; `answer` is the card answer it came as (A63)."""
        state = entry.shared
        if state is None:
            raise RcError("conflict", "the session is no longer attached")
        # A49: the files are written first, so a message refused for a bad one
        # changes nothing, and they are there whenever the CLI reads its words.
        written = await attachments.store(entry.session.session_id, uploads)
        await self._announce(entry, text, source, written)
        item = pending_item(text, request_id, source, uploads, written, mode)
        if self.limits.drives(state, source):
            # A63: the person's message closes the usage-limit menu with Escape, and goes as any
            # other, held while the limit has not reset; a menu that cannot be closed now stays.
            await self.limits.make_way(entry, source, answer)
        if (entry.queue or state.steers) and self.deliverable(state):
            # A turn's end drains from a task of its own, so a message the turn
            # held may not have gone yet: it goes first, and this one after it.
            await self.drain_locked(entry)
        if self.deliverable(state) and not entry.queue and not state.steers:
            if await self._inject(entry, item):
                return {"accepted": "sent"}
            # A bridge refuses only as it goes away; whatever delivers the
            # message next writes its files again from the bytes it kept (A49).
            await release(item)
        # Amendment A19: held is not delivered, and not a block either. The
        # bubble is drawn when the CLI takes the message, which is where the
        # terminal shows it too. An edited message is held where it was (A43).
        hold(entry.queue, item, queue_ts)
        await entry.channel.publish_queue(self.hub.queue_snapshot(entry))
        return {"accepted": "queued", "queued_id": str(item["id"])}

    async def steer(
        self,
        entry: SessionEntry,
        request_id: str,
        text: str,
        uploads: list[dict[str, Any]],
        source: str = "remote",
    ) -> bool:
        """Take a message into the running turn, to be handed over at its next step (A51).

        False, with nothing written, when the CLI runs no turn hooks or no turn:
        the message is then sent as any other is. A steered message is no queue
        entry and no block until the model has it, as A14 has it for Codex. A
        turn the usage limit stopped is not one to steer into, and a message
        sent then waits where the person sees it (A63).
        """
        state = entry.shared
        if state is None or not state.hooked or not state.busy:
            return False
        if self.limit_holds(state) or self.waiting_for_reset(state):
            return False
        written = await attachments.store(entry.session.session_id, uploads)
        await self._announce(entry, text, source, written)
        state.steers.append(pending_item(text, request_id, source, uploads, written, "auto"))
        return True

    async def _announce(
        self,
        entry: SessionEntry,
        text: str,
        source: str,
        written: list[attachments.Attachment],
    ) -> None:
        """A message is on its way: the session is live, and named after it if it was not."""
        try:
            # Amendment A15: held or injected, the message brings the session back.
            await entry.channel.revive()
            if source != "resume":
                # The resume prompt is the device's sentence, not a title (A35).
                await titles.from_prompt(entry.channel, text, attachments.wire_attachments(written))
        except Exception:
            await attachments.drop(written)
            raise

    async def drain_locked(self, entry: SessionEntry) -> None:
        """Release what waited once the transcript says the turn ended.

        The hub's drain task calls this holding the session's lock, as a send
        does: a second drain, or a message sent meanwhile, waits until this one
        is in the CLI and counts as in flight, so nothing overtakes it and
        nothing is injected into the turn it starts while its files are
        written (A19, A43). It is the turn's end a CLI without the turn hooks
        has, and the one a turn ended without `Stop` has (A51). The usage limit
        holds it until the limit resets and the CLI's menu is gone (A63). A
        command at the queue's head is typed here, and nowhere else (A85).
        """
        state = entry.shared
        if state is None or not self.deliverable(state) or not (entry.queue or state.steers):
            return
        state.inflight = None
        if not state.steers and await self.commands.come_first(entry, state):
            return
        items, took = self._turn_end_batch(entry, state)
        await self._deliver(entry, items, took)

    async def _deliver(
        self, entry: SessionEntry, items: list[dict[str, Any]], took: bool, at_stop: bool = False
    ) -> list[str]:
        """Inject these in order, and say which went; the bridge refusing stops the rest.

        A message it refused goes back under its own `ts` (A43), with whatever
        was to follow it, and their files with them: the next attempt writes
        them again (A49). A queue that changed is published once, at the end.
        """
        sent: list[str] = []
        for position, item in enumerate(items):
            if await self._inject(entry, item, at_stop):
                sent.append(str(item["message_id"]))
                continue
            for rest in items[position:]:
                await release(rest)
                hold(entry.queue, rest, int(rest["ts"]))
            took = True
            break
        if took:
            await entry.channel.publish_queue(self.hub.queue_snapshot(entry))
        return sent

    async def _inject(
        self, entry: SessionEntry, item: dict[str, Any], at_stop: bool = False
    ) -> bool:
        """Write one message into the channel; `at_stop`, for the turn after this one.

        Written at a turn's end, it is drawn when its row shows, after the turn
        it follows (`echo_delivered`). So is one written while the CLI holds an
        earlier message (`_behind`), which it takes first: the bubbles keep the
        order the CLI takes them in, and the message is one written at a
        turn's end in every other way too. Written into an idle CLI holding
        nothing, it is drawn now, and starts the turn the apps see (A19, A51).
        """
        state = entry.shared
        if state is None:
            return False
        written = await self._files(entry, item)
        if written is None:
            return False
        # The hub gives neither to a message it holds while no bridge is attached (A64).
        item.setdefault("block_id", item["id"])
        message_id = str(item.setdefault("message_id", str(uuid.uuid4())))
        prompt = attachments.describe(str(item["text"]), written)
        at_stop = at_stop or self._behind(entry, state)
        if not await state.attachment.inject(message_id, prompt):
            return False
        state.mark_inflight(message_id, at_stop)
        remember(entry, item)
        if at_stop:
            item["at_stop"] = True
            return True
        state.trigger = str(item.get("source") or "remote")
        await self._emit_message(entry, item, "delivered")
        await self._settle(entry)
        return True

    @staticmethod
    def _behind(entry: SessionEntry, state: SharedState) -> bool:
        """Whether the CLI holds, or may hold, an earlier message this one goes in after (A51).

        One it queued and has not started — a slow `Stop` hook of somebody's
        own or a dialog holding its queue — or one written for a turn's end
        whose row has not shown yet.
        """
        return bool(state.held_by_cli) or any(item.get("at_stop") for item in entry.sent.values())

    @staticmethod
    async def _files(
        entry: SessionEntry, item: dict[str, Any]
    ) -> list[attachments.Attachment] | None:
        """The files a held message's words name, written again if they are gone.

        A detachment takes them on purpose, and the size cap may have taken
        them while the message waited; the bytes it kept write them again.
        `None` means they could not be: the message stays held and is tried at
        the next idle point, like one the bridge refused.
        """
        written = item.get("written")
        if written is not None and not written:
            return []
        if written and await asyncio.to_thread(attachments.present, written):
            return list(written)
        await release(item)
        uploads = list(item.get("attachments") or [])
        try:
            item["written"] = await attachments.store(entry.session.session_id, uploads)
        except RcError:
            log.warning("a held message's attachments could not be written again")
            return None
        return list(item["written"])

    async def _emit_message(self, entry: SessionEntry, item: dict[str, Any], delivery: str) -> None:
        """The bubble: the words as typed and the files as names, never their paths.

        `shown` keeps the delivery last drawn, so a message drawn delivered is
        never drawn so again, and one drawn absorbed is when it goes in (A51).
        """
        item["shown"] = delivery
        written = item.get("written") or []
        await entry.channel.emit(
            "user_message",
            block_id=str(item["block_id"]),
            text=str(item["text"]),
            source=str(item.get("source") or "remote"),
            delivery=delivery,
            **({"attachments": attachments.wire_attachments(written)} if written else {}),
        )

    def steering(self, entry: SessionEntry, source: str) -> SharedSteering:
        """This session as the hub steers it (A51)."""
        return SharedSteering(control=self, entry=entry, source=source)

    # ---------------------------------------------------------------- typing

    async def terminal_back(self, entry: SessionEntry) -> None:
        """Give what the last client was attached to the time it has to dial this one (A86)."""
        carry_over = self.hub.carry_over
        until = asyncio.get_running_loop().time() + carry_over.dial_wait
        with contextlib.suppress(RcError):
            await carry_over.back(entry, until)

    def link_for(self, entry: SessionEntry) -> PtyLink | None:
        """The pseudo-terminal this session's CLI runs in, if the device owns one (A40)."""
        state = entry.shared
        return self.hub.ptys.get(state.attachment.pid) if state is not None else None

    def terminal(self, entry: SessionEntry) -> PtyLink:
        """The pseudo-terminal this session's CLI runs in, or the refusal (A40)."""
        link = self.link_for(entry)
        if link is None:
            raise RcError(
                "conflict", "this terminal cannot be typed into; start it again to attach"
            )
        return link

    @staticmethod
    def _drop_typed(state: SharedState) -> None:
        """The terminal went away mid-script: whoever is waiting gets a refusal."""
        pending, state.typed = state.typed, None
        if pending is not None:
            pending.resolve(None)

    def expect_echo(
        self, entry: SessionEntry, names: Sequence[str], bubble: Callable[[], Awaitable[object]]
    ) -> TypedCommand:
        """Claim the row of a command typed for an app, and the turn it may begin (A80).

        `names` begins with the one typed; the row may have any of them.
        """
        pending = self.expect(entry, names[0])
        pending.aliases = tuple(names[1:])
        pending.bubble = bubble
        state = entry.shared
        assert state is not None
        state.echo = pending
        state.asked_until = pending.expires_at
        return pending

    def expect(
        self, entry: SessionEntry, command: str, confirms: str = "", *, by_title: bool = False
    ) -> TypedCommand:
        """Claim the transcript rows the command about to be typed will leave.

        A rename is `by_title`: the CLI's `custom-title` row, not its wording,
        is what it waits for (A55).
        """
        state = entry.shared
        if state is None:
            raise RcError("conflict", "the session is no longer attached")
        pending = TypedCommand(
            command=command,
            confirms=confirms,
            done=asyncio.get_running_loop().create_future() if confirms or by_title else None,
            by_title=by_title,
        )
        state.typed = pending
        return pending

    def unclaim(self, entry: SessionEntry, pending: TypedCommand) -> None:
        """Give up the claim: the script failed, or nothing is coming."""
        state = entry.shared
        if state is not None and state.typed is pending:
            state.typed = None
        if state is not None and state.echo is pending:
            state.echo, state.asked_until = None, 0.0
        pending.resolve(None)

    def read_soon(self) -> None:
        """Have the transcript reader make its next pass now (A40).

        A command the device typed is confirmed by the rows it leaves, and
        waiting for the reader's next pass on its own, or for the scan that
        finds a transcript a fresh session has only just started, took longer
        than the confirmation waits.
        """
        if self.reader is not None:
            self.reader.read_soon()

    async def set_settings(
        self, entry: SessionEntry, model: str | None, effort: str | None
    ) -> None:
        """Type the settings change into the terminal and wait for it to take.

        The lock is what keeps a person's message from being injected between
        two of the device's keystrokes; the reply to `session.set` waits for
        the transcript, so the `Session` an app receives is what runs now.
        """
        async with entry.lock:
            typist = Typist(entry, self.terminal(entry), self)
            try:
                if model is not None:
                    await typist.set_model(model)
                if effort is not None:
                    await typist.set_effort(effort)
            except RcError as exc:
                state = entry.shared
                in_turn = state is not None and state.busy
                log.info("a setting was not changed", reason=exc.message, in_turn=in_turn)
                raise

    def set_ahead(self, entry: SessionEntry, effort: str) -> None:
        """Remember an effort set during a turn, which the turn's own rows do not say yet (A79)."""
        if entry.shared is not None:
            entry.shared.effort_ahead = effort

    def settings_seen(self, entry: SessionEntry, fields: dict[str, Any]) -> dict[str, Any]:
        """What the settings in a transcript row say of the session (A17).

        A row of the turn an effort was set in names the level before it, which is
        no change of the person's (A79).
        """
        state = entry.shared
        ahead = state.effort_ahead if state is not None else None
        if state is None or ahead is None or "effort" not in fields:
            return fields
        if fields["effort"] == ahead:
            state.effort_ahead = None
            return fields
        return {key: value for key, value in fields.items() if key != "effort"}

    async def stop(self, entry: SessionEntry) -> None:
        """Type Escape into the terminal to stop the turn running there (A42).

        The lock is the same one the other scripts hold, so a Stop never lands
        between two keystrokes of a settings change. Nothing is waited for: the
        CLI files `[Request interrupted by user]` and the transcript reader
        ends the turn from that row (A32). Background tasks holding the apps'
        turn open are another matter: the CLI is idle and Escape stops none of
        them, so Stop lets the hold go and ends the turn as interrupted, which
        is all "I am done waiting" can mean.
        """
        async with entry.lock:
            await self.interrupt(entry)

    async def interrupt(self, entry: SessionEntry) -> None:
        """The same, for whoever holds the session's lock."""
        await Typist(entry, self.terminal(entry), self).interrupt()
        await self._drop_background(entry)
        if self.reader is not None:
            # A turn hook's word stands for as long, and no hook tells of an Escape.
            self.reader.settle_soon(entry.session.session_id, PROMPT_GUARD)

    async def _drop_background(self, entry: SessionEntry) -> None:
        """Stop believing in the tasks the last `Stop` counted and the subagents, and show it."""
        state = entry.shared
        if state is None or not (state.background or state.agents.running):
            return
        state.background = 0
        state.agents.clear()
        await self._settle(entry, TurnEnd("interrupted"))

    @staticmethod
    def takes(entry: SessionEntry, listed: list[Command]) -> list[Command]:
        """The commands of a session that its terminal can be sent (A80).

        A CLI whose prompt box cannot be read before Enter takes `/compact` alone. An app that
        sends another, from a list it has kept, is told why.
        """
        state = entry.shared
        if state is None or takes_settings_in_turn(state.attachment.claude_version):
            return listed
        return [command for command in listed if f"/{command.name}" == COMPACT_COMMAND]

    async def typed_command(self, entry: SessionEntry, text: str) -> bool:
        """A `<command-name>` row: ours, or the person's own keystrokes (A32).

        True means the device typed it, so the row is not published: the app
        has its own bubble for a command it asked for, and a settings change
        is not a message at all.
        """
        state = entry.shared
        command = text.split(" ", 1)[0]
        if state is not None and self.limits.claims(state, command):
            # A63: what the usage-limit menu records for a row the device pressed.
            return True
        echo = state.echo if state is not None else None
        if state is not None and echo is not None and echo.echoed_by(command):
            if state.typed is echo:
                state.typed = None
            state.echo = None
            state.may_type_again()
            # Before anything the command brings, though its script may still look at the box.
            await echo.show()
            return True
        pending = state.typed if state is not None else None
        if pending is None or pending.expired:
            # A rename's `custom-title` row may be read before the command's own.
            return self.renaming(entry) and command == RENAME_COMMAND
        if command != pending.command:
            return False
        pending.seen = True
        return True

    async def command_output(self, entry: SessionEntry, text: str) -> None:
        """What the CLI printed back: the only thing that confirms a change.

        It also says when "Wait here" was taken in the usage-limit menu (A63).
        """
        await self.limits.command_output(entry, text)
        state = entry.shared
        pending = state.typed if state is not None else None
        if pending is None or not pending.confirms or not pending.seen:
            return
        if state is not None:
            state.typed = None
        said = text.lower()
        pending.resolve(said if pending.confirms in said else None)

    async def rename(self, entry: SessionEntry, name: str) -> str:
        """Type `/rename <name>` into the terminal and return the name the CLI took (A55).

        The caller holds `entry.lock`, which is what keeps a person's message
        from being injected between the keystrokes. A terminal the device does
        not own the keyboard of is not one it can reach.
        """
        link = self.link_for(entry)
        if link is None:
            raise RcError("unsupported", NOT_TYPEABLE)
        return await Typist(entry, link, self).rename(name)

    def quiet_for(self, entry: SessionEntry, seconds: float) -> None:
        """Take the rows the transcript gets for this long as a rename's (A55)."""
        state = entry.shared
        if state is not None:
            state.renaming_until = time.monotonic() + seconds

    def renaming(self, entry: SessionEntry) -> bool:
        """Whether a rename the device typed is under way, or has only just been done."""
        state = entry.shared
        return state is not None and time.monotonic() < state.renaming_until

    async def title_seen(self, entry: SessionEntry, text: str) -> None:
        """A `custom-title` row: the CLI's own word on what the session is now called.

        The next one after a rename's keystrokes is its confirmation, whoever
        wrote it, and the name it carries is the one the session has (A55).
        """
        state = entry.shared
        pending = state.typed if state is not None else None
        if state is None or pending is None or not pending.by_title:
            return
        state.typed = None
        state.renaming_until = time.monotonic() + RENAME_GRACE
        pending.resolve(text)

    # ------------------------------------------------------------- approvals

    async def permission_request(self, entry: SessionEntry, payload: dict[str, Any]) -> None:
        state = entry.shared
        if state is None:
            return
        channel_id = str(payload.get("request_id") or "")
        if not channel_id or channel_id in state.by_channel:
            return
        tool = str(payload.get("tool_name") or "Tool")
        description = str(payload.get("description") or "")
        preview = str(payload.get("input_preview") or "")
        if state.ended_calls and take_ended(state.ended_calls, tool, preview):
            # It was raised and answered in the terminal while no client ran.
            return
        if reads_session_file(entry.session.session_id, tool, previewed_input(preview)):
            # A49: an attachment the injected words named, which is the
            # session's own; the terminal's dialog closes with the answer.
            await state.attachment.relay_permission(channel_id, ALLOW)
            return
        approval = SharedApproval(
            request_id=str(uuid.uuid4()),
            channel_id=channel_id,
            block_id=str(uuid.uuid4()),
            tool=tool,
            title=approval_title(tool, preview, description, entry.session.cwd),
            input={"tool_name": tool, "description": description, "input_preview": preview},
        )
        state.approvals[approval.request_id] = approval
        state.by_channel[channel_id] = approval.request_id
        await self._emit_approval(entry, approval, status="pending")
        await self._settle(entry)
        self._look_soon(entry)

    async def approve(
        self, entry: SessionEntry, request_id: str, option_id: str, message: str | None = None
    ) -> dict[str, Any]:
        state = entry.shared
        if state is None:
            raise RcError("conflict", "the session is no longer attached")
        approval = state.approvals.get(request_id)
        if approval is not None and approval.plan is not None:
            return await self._approve_plan(entry, state, approval, option_id, message)
        if option_id not in BEHAVIORS:
            raise RcError("bad_request", "a shared session accepts only allow or deny")
        if approval is None:
            # Answered in the terminal, or from another app first. Claude Code
            # drops unknown ids silently, so this is a no-op either way.
            return {}
        self._forget(state, request_id)
        await state.attachment.relay_permission(approval.channel_id, option_id)
        await self._resolve(entry, approval, option_id, "remote")
        return {}

    @staticmethod
    def _forget(state: SharedState, request_id: str) -> None:
        approval = state.approvals.pop(request_id, None)
        if approval is not None:
            state.by_channel.pop(approval.channel_id, None)

    async def _approve_plan(
        self,
        entry: SessionEntry,
        state: SharedState,
        approval: SharedApproval,
        option_id: str,
        message: str | None,
    ) -> dict[str, Any]:
        """An app's choice on a plan card, handed to the hook that waits for it (A54)."""
        assert approval.plan is not None
        truncated = approval.plan.get("plan_truncated") is True
        if option_id not in {option["id"] for option in approval.plan["options"]}:
            raise RcError("bad_request", "that is not an option this plan offers")
        hook, approval.hook = approval.hook, None
        if hook is None:
            # The CLI stopped waiting on us, so the terminal's dialog has the
            # last word and the transcript will say how it ended.
            return {}
        if not await hook.answer(verdict(option_id, message, truncated)):
            # The hook has gone, so nothing took this choice.
            return {}
        self._forget(state, approval.request_id)
        await self._resolve(entry, approval, option_id, "remote")
        return {}

    async def plan_request(self, entry: SessionEntry, hook: HookQuestion) -> None:
        """Raise the plan the CLI is asking about as a block an app can answer (A54)."""
        state = entry.shared
        for approval in state.approvals.values() if state is not None else ():
            if _asks_again(approval.hook, hook):
                approval.hook = hook
                return
        plan = hook.input.get("plan")
        if state is None or not isinstance(plan, str) or not plan:
            await hook.answer(None)
            return
        fitted, cut = fit_plan(plan)
        fields = plan_fields(fitted, cut or hook.input.get("plan_truncated") is True)
        approval = SharedApproval(
            request_id=str(uuid.uuid4()),
            channel_id=f"plan:{uuid.uuid4()}",
            block_id=str(uuid.uuid4()),
            tool=PLAN_TOOL,
            title=fields["title"],
            input=fields["input"],
            plan=fields,
            hook=hook,
        )
        state.approvals[approval.request_id] = approval
        state.by_channel[approval.channel_id] = approval.request_id
        await self._emit_approval(entry, approval, status="pending")
        await self._settle(entry)
        self._look_soon(entry)

    async def _resolve(
        self, entry: SessionEntry, approval: SharedApproval, option_id: str, by: str
    ) -> None:
        self._waited(entry, approval.raised)
        await self._emit_approval(
            entry, approval, status="resolved", decision={"option_id": option_id, "by": by}
        )
        await self._settle(entry)

    # ------------------------------------------------------------- questions

    async def question(self, entry: SessionEntry, hook: HookQuestion) -> None:
        """Raise the CLI's own question as a block an app can answer (A20)."""
        if hook.tool == PLAN_TOOL:
            await self.plan_request(entry, hook)
            return
        state = entry.shared
        if state is None:
            await hook.answer(None)
            return
        if state.question is not None and _asks_again(state.question.hook, hook):
            state.question.hook = hook
            return
        try:
            questions = normalise_questions(hook.input)
        except ValueError as exc:
            log.warning("unusable question from the hook", reason=str(exc))
            await hook.answer(None)
            return
        # A second question while one is open means the first will never be
        # answered: the CLI has moved on, whatever its hook is still waiting for.
        await self._expire_question(entry, state)
        request_id = str(uuid.uuid4())
        state.question = SharedQuestion(
            request_id=request_id,
            block_id=f"question:{request_id}",
            questions=questions,
            hook=hook,
        )
        await self._emit_question(entry, state.question, status="pending")
        await self._settle(entry)
        self._look_soon(entry)

    async def answer(
        self, entry: SessionEntry, request_id: str, answers: dict[str, Any]
    ) -> dict[str, Any]:
        state = entry.shared
        if state is None:
            raise RcError("conflict", "the session is no longer attached")
        if self.limits.answers(state, request_id):
            # A63: the usage-limit menu, answered by its key in the terminal.
            await self.limits.answer(entry, request_id, answers)
            return {}
        question = state.question
        if question is None or question.request_id != request_id:
            # Answered in the terminal, or from another app first; either way
            # the CLI has what it needs and this reply changes nothing.
            return {}
        state.question = None
        self._waited(entry, question.raised)
        await question.hook.answer(answers_for_tool(question.questions, answers))
        await self._emit_question(entry, question, status="resolved", answers=answers, by="remote")
        await self._settle(entry)
        return {}

    async def question_answered(
        self, entry: SessionEntry, result: Any, call: str | None = None
    ) -> None:
        """The transcript shows the tool ran: the terminal answered first.

        A question paired with a subagent's call is answered by that call's own
        result, named by `call`, and never by the main thread's. Answers to other
        questions belong to the card before this one, which was answered while no
        client ran (A86).
        """
        state = entry.shared
        if state is None or state.question is None or state.question.call != call:
            return
        asked = {question["prompt"] for question in state.question.questions}
        if isinstance(result, dict) and result and not asked & result.keys():
            return
        question, state.question = state.question, None
        self._waited(entry, question.raised)
        await question.hook.answer(None)
        answers = answers_from_tool(question.questions, result)
        fields: dict[str, Any] = {"answers": answers} if answers else {}
        await self._emit_question(entry, question, status="resolved", by="terminal", **fields)
        await self._settle(entry)

    async def question_closed(self, entry: SessionEntry, hook: HookQuestion) -> None:
        """Claude Code stopped the hook, so nobody can answer this block now."""
        state = entry.shared
        if state is None:
            return
        for approval in state.approvals.values():
            if approval.hook is hook:
                approval.hook = None
        if state.question is None or state.question.hook is not hook:
            return
        await self._expire_question(entry, state)
        await self._settle(entry)
        if self.deliverable(state) and (entry.queue or state.steers):
            self.hub.schedule_drain(entry)

    async def hooks_lost(self, entry: SessionEntry) -> None:
        """The hooks that asked the last daemon and have not asked this one have gone (A86)."""
        state = entry.shared
        if state is None:
            return
        asked = [approval.hook for approval in state.approvals.values()]
        asked.append(state.question.hook if state.question is not None else None)
        for hook in asked:
            if hook is not None and hook.away:
                await self.question_closed(entry, hook)

    @staticmethod
    def hook_behind(state: SharedState, request_id: str) -> HookQuestion | None:
        """The hook that takes the answer to this card, where one does."""
        approval = state.approvals.get(request_id)
        if approval is not None:
            return approval.hook
        question = state.question
        return question.hook if question and question.request_id == request_id else None

    @staticmethod
    def _waited(entry: SessionEntry, raised: float) -> None:
        """A prompt raised at `raised` (wall clock) was answered: the subagents waited on it."""
        if entry.shared is not None:
            entry.shared.agents.waited(time.time() - raised)

    async def _expire_question(self, entry: SessionEntry, state: SharedState) -> None:
        question, state.question = state.question, None
        if question is None:
            return
        await question.hook.answer(None)
        await self._emit_question(entry, question, status="expired")

    @staticmethod
    async def _emit_question(
        entry: SessionEntry, question: SharedQuestion, *, status: str, **fields: Any
    ) -> None:
        await entry.channel.emit(
            "question",
            block_id=question.block_id,
            request_id=question.request_id,
            questions=[dict(item) for item in question.questions],
            status=status,
            **fields,
        )

    async def _emit_approval(
        self,
        entry: SessionEntry,
        approval: SharedApproval,
        *,
        status: str,
        decision: dict[str, str] | None = None,
    ) -> None:
        words = described(approval.tool, approval.input.get("description"))
        fields: dict[str, Any] = {
            "block_id": approval.block_id,
            "request_id": approval.request_id,
            "tool": approval.tool,
            "tool_kind": tool_kind(approval.tool),
            "title": approval.title,
            **approval_reason(words, approval.title),
            "input": dict(approval.input),
            "options": [dict(option) for option in APPROVAL_OPTIONS],
            "status": status,
        }
        if approval.plan is not None:
            fields.update(approval.plan)
        if decision is not None:
            fields["decision"] = decision
        await entry.channel.emit("approval", **fields)
