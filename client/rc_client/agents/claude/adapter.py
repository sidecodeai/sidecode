"""Drive one Claude Code session through `claude-agent-sdk`.

Two rules from the upstream recon shape this file: exactly one consumer of
`receive_messages()`, and `interrupt()` must be followed by draining until the
terminal `ResultMessage` under a single deadline.

A turn an app sees goes from `_open_turn` to `_end_turn`. The CLI has turns of its
own (`at_work.py`), and is handed messages while one runs, which it takes when it
can (`written.py`, A84). So the open turn is at one of three stages: Claude works
in it; its result is in and it is held for subagents, where Claude is idle or
answers what comes (`_held`); or its result is in and it ends (`_ending`).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable, Iterator
from typing import Any

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    CLIConnectionError,
    PermissionResultAllow,
    PermissionResultDeny,
    PermissionUpdate,
    ResultMessage,
    SystemMessage,
    ToolPermissionContext,
    UserMessage,
)
from claude_agent_sdk.types import PermissionRuleValue

from ...attachments import describe, drop, store, wire_attachments
from ...child_env import child_env_tombstones
from ...config import DEFAULT_CLAUDE_SETTING_SOURCES
from ...errors import RcError
from ...events import approval_reason
from ...logging_setup import logger
from ...models import UNSET, Command, SpeedSetting, now_ms
from ...sessions.channel import SessionChannel
from ...sessions.limits import LimitStop, claude_transcript_limit
from ..base import Emit, undelivered
from ..questions import answers_by_prompt, normalise_questions
from . import at_work, markers, personal, subagents, transcripts
from . import commands as slash
from . import effort as efforts
from .injected import from_agent
from .plans import KEEP, PLAN_TOOL, fit_plan, plan_fields, plan_from_file, plan_text, verdict
from .questions import QUESTION_TOOL
from .tools import described, reads_session_file, tool_kind, tool_title
from .translate import MAX_ERROR_CHARS, ClaudeTranslator
from .written import NAMES_PROMPTS, Prompt, Written

log = logger("rc_client.claude")

APPROVAL_TIMEOUT = 30 * 60.0
DRAIN_TIMEOUT = 15.0
# How long a Stop waits for a message that is being written to the CLI, which is to read that first.
# One not written by then hangs in the full pipe, and the Stop gets behind it all the same.
WRITE_TIMEOUT = 2.0
DEFAULT_MODEL_ID = "default"
# How long the CLI may take to start. The SDK allows it a minute, which a busy computer can need
# for what takes a second otherwise, and reads another limit from its environment alone.
START_TIMEOUT = 120.0
START_TIMEOUT_ENV = "CLAUDE_CODE_STREAM_CLOSE_TIMEOUT"
TOO_SLOW = "Claude Code did not start in time; this computer may be busy"
CLOSED = "the session was closed"
# What follows a bubble whose message the CLI never got (A49).
UNREAD = "the agent was stopped before it read your message"
# The same for one that the CLI may have been at.
UNANSWERED = "the agent was stopped before it answered your message"
# How often a turn held open for its subagents asks whether they are done, and how long the CLI has
# then to begin the turn that reports on the last of them.
SUBAGENT_POLL_S = 5.0
# How long a CLI that says it is idle may leave a prompt untaken. A loaded computer can leave a
# process standing for tens of seconds, and what it reads after that it answers all the same.
UNTAKEN_S = 60.0
# How long it may leave a turn without its result. Shorter than `DRAIN_TIMEOUT`, so a Stop starts no
# CLI again that only had nothing to stop.
UNENDED_S = 10.0
# How long the CLI has to answer a request to rename its session (A55).
RENAME_TIMEOUT = 10.0

TurnEndCallback = Callable[[], Awaitable[None]]


def _approval_options() -> list[dict[str, str]]:
    return [
        {"id": "allow", "label": "Allow", "style": "primary"},
        {"id": "allow_session", "label": "Allow for this session", "style": "secondary"},
        {"id": "deny", "label": "Deny", "style": "danger"},
    ]


class ClaudeRunner:
    """One live Claude session: the SDK client, its pump and pending prompts."""

    agent = "claude"
    # The CLI the SDK runs is the device's own, which it stops when nobody uses it (A58).
    private_process = True

    def __init__(
        self,
        channel: SessionChannel,
        *,
        binary: str | None,
        cwd: str,
        model: str | None = None,
        permission_mode: str | None = None,
        effort: str | None = None,
        resume: str | None = None,
        session_id: str | None = None,
        setting_sources: list[str] | None = None,
        steers: bool = False,
        on_turn_end: TurnEndCallback | None = None,
        on_session_id: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.channel = channel
        self._binary = binary
        self._cwd = cwd
        self._model = model
        self._permission_mode = permission_mode
        self._effort = effort
        self._applied_effort = effort
        self._resume = resume
        self._session_id = session_id
        self._setting_sources = (
            list(setting_sources)
            if setting_sources is not None
            else list(DEFAULT_CLAUDE_SETTING_SOURCES)
        )
        self._on_turn_end = on_turn_end
        self._on_session_id = on_session_id
        self._client: ClaudeSDKClient | None = None
        self._opening: asyncio.Task[None] | None = None
        self._pump: asyncio.Task[None] | None = None
        self._translator = ClaudeTranslator(cwd=cwd)
        # Every turn has its own: a Stop that gives up on one must not end the next.
        self._turn_done = asyncio.Event()
        self._turn_done.set()
        self._turn_started_at = 0
        self._interrupting = False
        # A turn whose result has arrived while the subagents it started are
        # still running: the completion waiting to be published, and the task
        # watching for the last of them.
        self._held: dict[str, Any] | None = None
        self._hold: asyncio.Task[None] | None = None
        self._subagents: subagents.SubagentWatch | None = None
        self._cli_since = 0.0
        # The turn that some task is ending, by its event: everybody else waits for that.
        self._ending: asyncio.Event | None = None
        # Whether the CLI takes messages during a turn (A84). One too old for that is told nothing
        # of what follows, and is never at work by it.
        self._steers = steers
        self._written = Written()
        self._work = at_work.AtWork()
        # Held while the CLI is written a message, and while the turn for it opens.
        self._writing = asyncio.Lock()
        # Whether the open turn had a result that did not end it.
        self._went_on = False
        # What ends a turn that the CLI, by its own word, has nothing left to do for.
        self._lapse: asyncio.Task[None] | None = None
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._reported_session_id: str | None = None
        self._resolved_locally = False
        self._closed = False
        # Whether the CLI has to be started again before it gets anything: it is gone, it did not
        # come up, or it takes no new effort level while it runs.
        self._down = False
        self._restarting = asyncio.Lock()

    # ------------------------------------------------------------- lifecycle

    def _options(self, plugin: str | None = None) -> ClaudeAgentOptions:
        model = None if self._model in (None, DEFAULT_MODEL_ID) else self._model
        options: dict[str, Any] = {
            "cwd": self._cwd,
            "include_partial_messages": True,
            "can_use_tool": self._can_use_tool,
            "env": child_env_tombstones(),
            "stderr": self._on_stderr,
            # Without this the CLI loads the machine's user-level settings, and
            # auto-approval there (`permissions.defaultMode: "auto"`, or a
            # PermissionRequest hook) resolves the request in-process and
            # cancels our `can_use_tool` call, so a remote user never decides.
            "setting_sources": self._setting_sources,
        }
        if plugin:
            options["plugins"] = [{"type": "local", "path": plugin}]
        if model:
            options["model"] = model
        if self._permission_mode:
            options["permission_mode"] = self._permission_mode
        if self._effort:
            options["effort"] = self._effort
        if self._resume:
            options["resume"] = self._resume
        elif self._session_id:
            # Claude only reports its session id after the first prompt, so a session created
            # remotely names itself up front: PROTOCOL.md section 0 makes `session_id` the id the
            # app subscribes with, and it must not change under a live subscription.
            options["session_id"] = self._session_id
        if self._binary:
            options["cli_path"] = self._binary
        if self._steers:
            options["extra_args"] = dict(NAMES_PROMPTS)
            options["env"].update(at_work.SAYS_STATE)
        return ClaudeAgentOptions(**options)

    def _on_stderr(self, line: str) -> None:
        log.debug("claude stderr", chars=len(line))

    async def start(self) -> None:
        plugin = await personal.plugin_for(self._setting_sources)
        try:
            await self._connect(plugin)
        except Exception as exc:
            if plugin is None or isinstance(exc, RcError):
                raise
            # An organisation can forbid plugins from a folder (`disableSideloadFlags`), and Claude
            # Code then ends as it starts. The session matters more than they do.
            log.warning("claude ended with the person's skills; starting it without them")
            await self._connect(None)
        self._pump = asyncio.create_task(self._pump_loop())

    async def _connect(self, plugin: str | None) -> None:
        os.environ.setdefault(START_TIMEOUT_ENV, str(int(START_TIMEOUT * 1000)))
        if self._closed:
            raise RcError("conflict", CLOSED)
        # One chosen from here on is not what the CLI starts with.
        self._applied_effort = self._effort
        self._subagents, self._cli_since = None, time.time()
        self._client = ClaudeSDKClient(options=self._options(plugin))
        # A task of its own, which a close can stop: this may take minutes.
        self._opening = asyncio.create_task(self._client.connect())
        try:
            await self._opening
        except asyncio.CancelledError:
            # A close stops the start, and not whoever waits for it.
            waiting = asyncio.current_task()
            if waiting is None or waiting.cancelling() or not self._closed:
                raise
        except Exception as exc:
            if isinstance(exc.__cause__, TimeoutError):
                raise RcError("agent_unavailable", TOO_SLOW) from exc
            raise
        if self._closed:
            raise RcError("conflict", CLOSED)

    async def close(self) -> None:
        """Let go of the CLI for good; a restart under way and a Stop end with it."""
        self._closed = True
        self._turn_done.set()
        if self._opening is not None:
            self._opening.cancel()
            await asyncio.wait({self._opening})
        await self._let_go()

    async def _let_go(self) -> None:
        for future in self._pending.values():
            if not future.done():
                future.cancel()
        self._pending.clear()
        if self._pump is not None:
            self._pump.cancel()
            await asyncio.wait({self._pump})
            self._pump = None
        await self._stop_hold()
        self._call_off_lapse()
        self._held = self._ending = None
        self._work = at_work.AtWork()
        try:
            await self._written.recall(self._client)
            await self._settle_untaken(self._written)
        finally:
            if self._client is not None:
                with contextlib.suppress(Exception):
                    await self._client.disconnect()
                self._client = None

    async def shutdown(self) -> None:
        """A39: the CLI is this device's own, so letting go of it ends it."""
        await self.close()

    async def _reconnect(self) -> None:
        """Rebuild the SDK connection, resuming the same transcript.

        A message and a Stop can both come to it. The second finds the CLI up again.
        """
        async with self._restarting:
            if not self._down:
                return
            resume = self._translator.session_id or self._resume
            await self._let_go()
            self._resume = resume
            self._translator = ClaudeTranslator(cwd=self._cwd)
            self._translator.session_id = resume
            try:
                await self.start()
            except RcError:
                raise
            except Exception as exc:
                failed = f"could not restart Claude Code: {exc}"
                raise RcError("agent_unavailable", failed) from exc
            self._down = False

    # ------------------------------------------------------------------ pump

    async def _pump_loop(self) -> None:
        client = self._client
        if client is None:
            return
        failure = None
        try:
            async for message in client.receive_messages():
                await self._consume(message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            failure = type(exc).__name__
        if self._closed:
            return
        self._down = True
        log.warning("claude ended by itself", error=failure, busy=self.busy)
        await self._stop_hold()
        self._call_off_lapse()
        if self._ending is not None:
            await self._ending.wait()
        self._work = at_work.AtWork()
        # One told to quit while nothing went on leaves nothing to say.
        if failure is not None or self.busy or self._written:
            try:
                await self.channel.flush_all()
                await self.channel.error("the Claude session ended unexpectedly", code="internal")
                await self.channel.set_state("error", "agent connection lost")
                await self._settle_untaken(self._written)
            finally:
                self._turn_done.set()

    async def _consume(self, message: Any) -> None:
        if self._steers and await self._heard(message):
            return
        completion: dict[str, Any] | None = None
        for emit in self._translator.feed(message):
            if emit.kind == "turn_completed":
                completion = dict(emit.fields)
                continue
            await self._apply(emit)
        captured = self._translator.session_id
        if captured and captured != self._reported_session_id and self._on_session_id:
            self._reported_session_id = captured
            await self._on_session_id(captured)
        if completion is None or (self._steers and not await self._ends_turn(message)):
            return
        await self._finish_turn(completion)

    async def _apply(self, emit: Emit) -> None:
        if emit.delta:
            fields = dict(emit.fields)
            block_id = str(fields.pop("block_id"))
            delta = str(fields.pop("delta", ""))
            await self.channel.emit_delta(emit.kind, block_id, delta, **fields)
            return
        if emit.kind == "todos":
            await self.channel.publish_todos(list(emit.fields.get("items") or []))
            return
        if emit.kind == "meta":
            await self.channel.set_meta(**emit.fields)
            return
        if emit.kind == "error":
            # A failure stands below all that was streamed before it came.
            await self.channel.flush_all()
        await self.channel.emit(emit.kind, **emit.fields)

    # ---------------------------------------- what the CLI says of itself (A84)

    async def _heard(self, row: Any) -> bool:
        """Follow what a row says of our prompts and of the CLI; whether it says nothing else."""
        if self._ending is not None:
            # Another task is ending the turn, and opens the next one for what comes now.
            await self._ending.wait()
        if isinstance(row, UserMessage):
            return await self._takes(row.uuid)
        if not isinstance(row, SystemMessage):
            return False
        if row.subtype == "init":
            await self._begins()
            return False
        state = at_work.said_state(row)
        if state is not None:
            self._says(state)
            return True
        return await self._refuses(markers.informational(row.data) or "")

    async def _takes(self, name: str | None) -> bool:
        """The CLI names a prompt as it takes it, which is where its message stands (A14)."""
        prompt = self._written.claim(name)
        if prompt is None:
            return False
        self._work.takes_prompt()
        self._call_off_lapse()
        await self._show(prompt)
        return True

    async def _begins(self) -> None:
        """The CLI begins a turn. Where none is open it does so by itself, and an app sees that."""
        self._work.begins()
        self._written.turn_begins()
        self._call_off_lapse()
        if not self.busy and self._reachable:
            await self._open_turn("agent")

    async def _refuses(self, line: str) -> bool:
        """A `UserPromptSubmit` hook of the person's stopped a prompt, and the CLI says why."""
        refused = self._written.refused(line)
        if refused is None:
            return False
        prompt, reason = refused
        await self._set_aside(prompt, reason[:MAX_ERROR_CHARS])
        return True

    def _says(self, state: str) -> None:
        self._work.says(state)
        self._call_off_lapse()
        if state == at_work.IDLE and (self._turn_left or self._written):
            self._lapse = asyncio.create_task(self._settle_lapsed())

    async def _ends_turn(self, result: ResultMessage) -> bool:
        """Whether Claude is through with the open turn, now that a turn of the CLI's has a result.

        It is not while a prompt waits that the open turn is to answer: the CLI had begun a turn by
        itself before that one, or takes a command and a message one after the other. A Stop ends
        the open turn all the same, and what waits is the next.
        """
        self._call_off_lapse()
        if not from_agent({"origin": result.origin}):
            prompt = self._written.passed_over()
            if prompt is not None:
                await self._show(prompt)
        # From here on a held turn can end, and that stands below the message.
        self._work.ends()
        over = self._interrupting or not self._written.awaited
        self._went_on = self._went_on or not over
        return over and self.busy

    async def _settle_lapsed(self) -> None:
        """End what a CLI that is idle has left over: a prompt it never took, or the turn itself.

        Its word that it is idle can cross a prompt on its way to it, so each is given a while. A
        close takes it at its word for the turn alone: it asks what has become of the prompts.
        """
        closing = self.channel.closing
        left = [] if closing else list(self._written)
        if not closing:
            await at_work.running_for(UNTAKEN_S if left else UNENDED_S)
        self._lapse = None
        log.warning("claude is idle and has left something over", prompts=len(left))
        await self._settle_untaken(left)
        if self._work.turn is not None:
            # Claude has gone on meanwhile, and says it when it is idle again.
            return
        if self._written and not closing:
            # Another has come since.
            self._call_off_lapse()
            self._lapse = asyncio.create_task(self._settle_lapsed())
        elif self._turn_left:
            await self._end_turn("interrupted" if self._interrupting else "error", self._elapsed())
        else:
            await self._tell_idle()

    @property
    def _turn_left(self) -> bool:
        """Whether a turn is open that got no result, though the CLI's last word is `idle`."""
        going = self.busy and self._held is None and self._ending is None
        return going and self._work.rested.is_set()

    def _call_off_lapse(self) -> None:
        lapse, self._lapse = self._lapse, None
        if lapse is not None:
            lapse.cancel()

    async def _settle_untaken(self, prompts: Iterable[Prompt]) -> None:
        """Show those the CLI will not take any more, and what became of each.

        They leave the list one at a time: where this is cut off, the others still wait.
        """
        for prompt in prompts:
            if not self._written.take_back(prompt):
                continue
            if prompt.begun:
                # Claude's own record of the conversation can have it by now, and names its files.
                await self._show(prompt)
                await self.channel.notice("warn", UNANSWERED)
            else:
                await self._set_aside(prompt, UNREAD)

    # ----------------------------------------------------------------- turns

    async def _open_turn(self, trigger: str) -> None:
        """Begin a turn, which is to answer all that waits. The session is busy from here on."""
        self._turn_done = asyncio.Event()
        self._turn_started_at = now_ms()
        self._interrupting = self._went_on = False
        self._held = None
        self._translator.begin_turn()
        self._written.await_all()
        await self.channel.begin_turn(trigger)

    async def _finish_turn(self, completion: dict[str, Any]) -> None:
        """End the turn, unless work this session started is still running.

        Working means all of it (`docs/DESIGN.md`): a parent that
        hands its work to background subagents and ends its own turn is still
        working, so the turn — and everything hanging off its end, the
        `turn_completed` event, the gateway's "Turn finished" push — waits for
        the last of them. The waiting runs off the message pump so the
        continuation the CLI streams when a subagent's result comes back still
        arrives, and it belongs to this same turn: a second result while one is
        held replaces the stop reason rather than starting anything. What is
        sent meanwhile goes into it too, for Claude itself is free (A84).
        """
        self._held = completion
        if self._hold is None:
            with self._while_ending():
                if not await self._outlives_result():
                    duration = 0 if self._went_on else int(completion.get("duration_ms") or 0)
                    await self._close_turn(duration)
                    return
            self._hold = asyncio.create_task(self._hold_for_subagents())
        await self._tell_idle()

    @contextlib.contextmanager
    def _while_ending(self) -> Iterator[asyncio.Event]:
        """This task is the one that ends the open turn; it is handed the event of that turn."""
        done = self._ending = self._turn_done
        try:
            yield done
        finally:
            if self._ending is done:
                self._ending = None

    async def _outlives_result(self) -> bool:
        """Whether subagents keep the turn open now that Claude is through with it.

        Never one the person interrupted, because they said stop, and because `interrupt` is
        already waiting on it. Nor one that leaves a message: the next turn answers that at once,
        and waits for the subagents in its place.
        """
        if self._interrupting or self._written:
            return False
        working = await self._subagents_working()
        return working and not (self._interrupting or self._written)

    async def _hold_for_subagents(self) -> None:
        """Keep the turn open until the last subagent has finished and Claude is idle too."""
        context: dict[str, Any] = {}
        try:
            while True:
                await self._all_quiet()
                context = await self._context_usage()
                if not self._claude_works:
                    break
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("subagent watch failed; ending the turn")
        self._hold = None
        await self._close_turn(0, context)

    async def _all_quiet(self) -> None:
        """Wait until no subagent works and Claude has nothing left to do.

        It begins a turn by itself to report on the last of them, a moment after that one has
        finished. So its word that it is idle counts where it was given since then, and without one
        it has until the next look to begin.
        """
        rested = self._work.rested
        looked = False
        while True:
            if await self._subagents_working() or self._claude_works:
                looked = False
                rested.clear()
            elif looked or not self._steers:
                return
            else:
                looked = True
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(rested.wait(), SUBAGENT_POLL_S)

    async def _stop_hold(self) -> None:
        """Drop the task watching the subagents; the turn ends without them."""
        hold, self._hold = self._hold, None
        if hold is None or hold is asyncio.current_task():
            return
        hold.cancel()
        await asyncio.wait({hold})

    async def _close_turn(self, duration_ms: int, context: dict[str, Any] | None = None) -> None:
        """Publish the completion that has been waiting, and let the queue drain.

        `duration_ms` of zero means measure it here, which is what a turn held
        open for its subagents reports: the result's own figure covers the CLI's
        turn alone, and the person watched all of it. `context` is how full the
        context is, where that was asked already.
        """
        completion, was_open = self._held, self.busy
        if completion is None:
            return
        with self._while_ending() as done:
            usage = dict(completion.get("usage") or {})
            usage.update(await self._context_usage() if context is None else context)
            limit = completion.get("limit")
            limit = await self._limit_reset(limit) if isinstance(limit, LimitStop) else None
            if was_open and done.is_set():
                # The session was let go of meanwhile.
                return
            stopped = self._interrupting and limit is None
            stop_reason = "interrupted" if stopped else str(completion["stop_reason"])
            await self._end_turn(stop_reason, duration_ms or self._elapsed(), usage or None, limit)

    async def _end_turn(
        self,
        stop_reason: str,
        duration_ms: int,
        usage: dict[str, Any] | None = None,
        limit: LimitStop | None = None,
    ) -> None:
        """End the open turn, and open the next one at once where Claude goes on (A84).

        That is with what it was sent during this one and has not taken yet, or with a turn it has
        begun by itself since. The session is busy all along then, and whoever waits for the end of
        this turn hears of it once the next is open.
        """
        with self._while_ending() as done:
            try:
                # It can be at any of the others: in a close as well, where it lives on for a while.
                await self._settle_untaken([prompt for prompt in self._written if prompt.dropped])
                await self.channel.end_turn(stop_reason, duration_ms, usage, limit=limit)
                self._interrupting = False
                self._translator.clear_interrupt()
                goes_on = "remote" if self._written else self._work.turn
                if goes_on is not None and self._reachable:
                    await self._open_turn(goes_on)
            finally:
                self._held = None
                done.set()
        await self._tell_idle()

    def _elapsed(self) -> int:
        return max(0, now_ms() - self._turn_started_at)

    async def _tell_idle(self) -> None:
        """Let the queue go on where Claude has nothing to do, the turn over or not."""
        if self.agent_idle:
            await self._notify_turn_end()

    async def _notify_turn_end(self) -> None:
        if self._on_turn_end is not None:
            await self._on_turn_end()

    async def _subagents_working(self) -> bool:
        """Whether any subagent of this session has not finished yet."""
        watch = self._subagents
        if watch is None:
            session_id = self._translator.session_id or self.channel.session.session_id
            path = await asyncio.to_thread(transcripts.find_transcript, session_id)
            if path is None:
                return False
            watch = subagents.SubagentWatch.for_transcript(path, since=self._cli_since)
            self._subagents = watch
        return await asyncio.to_thread(watch.working)

    async def _limit_reset(self, limit: LimitStop) -> LimitStop:
        """Fill in when the window resets, which only the transcript records (A35).

        The SDK's result says the request was refused with 429 and no more; the
        CLI writes the window and its reset into the session's own transcript,
        whose path the device already knows.
        """
        session_id = self._translator.session_id or self.channel.session.session_id
        path = transcripts.find_transcript(session_id)
        if path is None:
            return limit
        found = await asyncio.to_thread(claude_transcript_limit, path)
        return found or limit

    async def _context_usage(self) -> dict[str, Any]:
        client = self._client
        if client is None or self._written:
            # What waits is answered next, and the end of that says it.
            return {}
        try:
            usage = await asyncio.wait_for(client.get_context_usage(), timeout=5.0)
        except Exception:
            return {}
        total = usage.get("totalTokens")
        window = usage.get("rawMaxTokens") or usage.get("maxTokens")
        result: dict[str, Any] = {}
        if isinstance(total, int):
            result["context_used"] = total
        if isinstance(window, int):
            result["context_window"] = window
        return result

    # --------------------------------------------------------------- driving

    @property
    def busy(self) -> bool:
        return not self._turn_done.is_set()

    @property
    def _claude_works(self) -> bool:
        """Whether Claude itself is at something, or was handed something it has yet to take."""
        return self._work.turn is not None or bool(self._written)

    @property
    def agent_idle(self) -> bool:
        """Whether Claude has nothing to do: no turn is open, or one that waits for subagents."""
        held = self._steers and self._hold is not None
        return not self.busy or (held and not self._claude_works)

    @property
    def _reachable(self) -> bool:
        """Whether there is a CLI to go on with, in a session that stays."""
        return not (self._down or self._closed or self.channel.closing)

    @property
    def supports_steer(self) -> bool:
        return self._steers

    @property
    def _steerable(self) -> bool:
        return self._steers and self.busy and self._reachable and not self._interrupting

    async def steer(self, text: str, block_id: str | None = None) -> bool:
        return await self.steer_with_attachments(text, [], block_id)

    async def steer_with_attachments(
        self, text: str, attachments: list[dict[str, Any]], block_id: str | None = None
    ) -> bool:
        """Hand Claude a message while it works, as Enter does in its terminal (A84).

        Its `user_message` follows where Claude takes it. One that does not get to the CLI leaves
        nothing behind here and waits in the queue.
        """
        if not self._steerable:
            return False
        prompt = await self._compose(text, attachments, "remote", block_id)
        if self._steerable and await self._hand_over(prompt):
            return True
        await drop(prompt.files)
        return False

    async def _hand_over(self, prompt: Prompt) -> bool:
        """Write a prompt during a turn; False when nothing of it can have reached the CLI.

        Where this is cut off it may have, so the prompt goes on waiting to be taken.
        """
        client = self._client
        if client is None:
            return False
        self._written.add(prompt)
        try:
            async with self._writing:
                await client.query(prompt.row())
        except Exception as exc:
            log.warning("claude was not handed a message", error=type(exc).__name__)
            # The end of the CLI may have had it shown already, as one that was not read.
            return not self._written.take_back(prompt)
        return True

    async def _compose(
        self,
        text: str,
        attachments: list[dict[str, Any]] | None,
        source: str,
        block_id: str | None,
    ) -> Prompt:
        """A message as Claude reads it and as the conversation shows it, its files stored."""
        files = await store(self.channel.session.session_id, attachments)
        bubble: dict[str, Any] = {
            "block_id": block_id or f"user:{uuid.uuid4()}",
            "text": text,
            "source": source,
        }
        if files:
            bubble["attachments"] = wire_attachments(files)
        return Prompt(describe(text, files), files, bubble)

    async def _show(self, prompt: Prompt) -> None:
        """Publish the message of a prompt below all that came before it, unless it is out."""
        await self.channel.flush_all()
        bubble, prompt.bubble = prompt.bubble, None
        if bubble is not None:
            await self.channel.emit("user_message", **bubble)

    async def _set_aside(self, prompt: Prompt, why: str) -> None:
        """Show a message Claude will not read, with the reason below it, and drop its files."""
        await self._show(prompt)
        await self.channel.notice("warn", why)
        # Last, for it takes a while, and the next message can cut off what goes on meanwhile.
        await drop(prompt.files)

    async def send(
        self,
        text: str,
        attachments: list[dict[str, Any]] | None = None,
        source: str = "remote",
        block_id: str | None = None,
    ) -> None:
        """Publish the message, then start the turn that answers it.

        With a turn open it goes into that one (A84): Claude is idle in it, or
        began it by itself a moment ago, or goes on in it after a Stop with what
        it had not taken yet. Where Claude is at work the message is published
        when it takes it, as a steered one is.

        A message whose prompt never reaches the CLI takes its files with it
        (A49): nothing will ever read the paths. Its bubble stays, and a notice
        says so below it, because the answer to the request reaches the app that
        sent it alone. That includes a send stopped on the way, as a close stops
        a drain (A39); the cancellation itself goes on.
        """
        if self._closed:
            raise RcError("conflict", CLOSED)
        if self._client is None and not self._down:
            raise RcError("agent_unavailable", "the Claude session is not connected")
        prompt = await self._compose(text, attachments, source, block_id)
        try:
            if not self._claude_works:
                # The message goes out before the SDK is touched. Claude may have
                # to start again first, which takes seconds, and the apps have
                # drawn this bubble already.
                await self._show(prompt)
            await self._query(prompt, source)
        except asyncio.CancelledError:
            await self._set_aside(prompt, UNREAD)
            raise
        except Exception as exc:
            await self._set_aside(prompt, undelivered(exc))
            raise

    async def _query(self, prompt: Prompt, source: str) -> None:
        """Hand the prompt to a CLI that runs at the effort level the person chose."""
        await self._make_ready()
        client = self._client
        if client is None:
            raise RcError("agent_unavailable", "the Claude session is not connected")
        if self._closed or self.channel.closing:
            # The close came after this had set out, and saw nothing to stop.
            raise RcError("conflict", CLOSED)
        opens = not (self._steers and self.busy)
        if self._steers:
            # One that is shown already is answered in the turn it stands in.
            prompt.awaited = prompt.bubble is None
            self._written.add(prompt)
        try:
            async with self._writing:
                if opens:
                    await self._open_turn(source)
                    await self._show(prompt)
                await client.query(prompt.row() if self._steers else prompt.text)
        except asyncio.CancelledError:
            self._written.take_back(prompt)
            if opens:
                await self._abandon_turn("interrupted")
            raise
        except Exception as exc:
            waited = self._written.take_back(prompt)
            if opens:
                self._down = True
                await self._abandon_turn("interrupted" if self._interrupting else "error")
            if self._steers and not waited:
                # The end of the CLI had it shown already, as one that was not read.
                return
            raise RcError(
                "agent_unavailable", f"claude query failed: {type(exc).__name__}"
            ) from exc

    async def _make_ready(self) -> None:
        """Start the CLI again where nothing less will do.

        That takes a second, and minutes on a busy computer, so it is for a CLI that is gone or
        takes no new effort level while it runs. An open turn goes on at the level it has.
        """
        if self._down:
            await self.channel.notice("info", "starting Claude again")
        elif await self._apply_effort() or self.busy:
            return
        else:
            self._down = True
            await self.channel.notice("info", "restarting Claude to apply the new effort level")
        await self._reconnect()

    async def _apply_effort(self) -> bool:
        """Have the running CLI work at the effort level the person chose; whether it does."""
        level = self._effort
        if level == self._applied_effort:
            return True
        # What it works at is not known again until it has said so.
        self._applied_effort = None
        try:
            if level is None or not await efforts.change(self._client, level):
                return False
        except TimeoutError:
            # It reads the request before the message that follows, and the one after that
            # asks again.
            return True
        self._applied_effort = level
        return True

    async def _abandon_turn(self, stop_reason: str) -> None:
        """End a turn whose prompt never got to the CLI: no result is coming to end it."""
        if self.channel.session.turn is not None:
            await self._end_turn(stop_reason, self._elapsed())
            return
        self._turn_done.set()
        await self._notify_turn_end()

    async def interrupt(self) -> bool:
        """Stop the open turn, and be back once it is over.

        What Claude has been sent and has not taken yet stays, and is the next turn by then (A84).
        """
        client = self._client
        if client is None or not self.busy:
            return False
        done, again = self._turn_done, self._interrupting
        self._interrupting = True
        await self._stop_hold()
        if self._down or done.is_set():
            # Claude is gone or is being started again, and whoever sees to that ends the turn. Or
            # another Stop was quicker.
            await done.wait()
            return True
        if self._held is not None and self._ending is None and not self._claude_works:
            # The CLI's own turn is long over; what is still running are the
            # subagents it started. There is nothing on the SDK to interrupt, so
            # the turn the device held open ends here, as interrupted. The
            # translator is left alone: no further result is coming for a turn
            # the CLI has already ended.
            # A limit is only ever published beside an `error` stop (A35).
            self._held.pop("limit", None)
            await self._close_turn(0)
            return True
        # Told again, Claude could be at what waits by then, which only a close is to stop too.
        once = not again or self.channel.closing
        if once and await self._cut_off(client, done):
            await self._end_turn("interrupted", self._elapsed())
            return True
        if not await at_work.running_for(DRAIN_TIMEOUT, done):
            await self._give_up_turn(done)
        return True

    async def _cut_off(self, client: ClaudeSDKClient, done: asyncio.Event) -> bool:
        """Have the CLI stop what it is at, and say whether that was nothing.

        Otherwise a result follows, which ends the turn. None does for a prompt that the CLI was
        written a moment ago and has not begun with. It drops that at a close. After a Stop of a
        turn that subagents held open it goes on with it, for the Stop was used up on those.
        """
        closing, held = self.channel.closing, self._held is not None
        if self._ending is not done:
            self._held = None
            self._translator.mark_interrupted()
            await self.channel.set_state("running", "interrupting")
            # A turn parked on an approval can never reach its ResultMessage, so
            # release every pending prompt before starting the drain clock.
            self._cancel_pending("Interrupted before the user answered.")
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(WRITE_TIMEOUT), self._writing:
                # A message on its way goes first. A Stop that Claude read before it is not for it.
                pass
        if not closing and (self._ending is done or done.is_set()):
            # Its result is here, and Claude may be at the next turn, which goes on. At a close
            # that is stopped too: nobody waits for an answer any more.
            return False
        dropped = closing and await self._written.recall(client)
        idle = self._steers and self._work.turn is None
        try:
            kept = await self._written.interrupt(client)
        except Exception:
            log.warning("claude interrupt call failed; draining anyway")
            kept = False
        if self._ending is not None:
            # Its result has come after all, or the turn before it is still being ended.
            await self._ending.wait()
        # It can deny that it has dropped a prompt, and says that it is idle then.
        nothing = (dropped or self._work.rested.is_set()) if closing else (held and kept)
        return idle and nothing and not done.is_set()

    async def _give_up_turn(self, done: asyncio.Event) -> None:
        """End a turn that does not stop, by starting the CLI again."""
        if self._down or self._ending is done:
            # An earlier Stop is at it already, or its result has come after all.
            await done.wait()
            return
        self._down = True
        log.warning("claude drain timed out; reconnecting the session")
        try:
            await self.channel.notice("warn", "the agent did not stop in time; reconnecting")
            await self._reconnect()
        finally:
            # It may have ended by itself after all, or with the session.
            if not done.is_set():
                await self._end_turn("interrupted", self._elapsed())

    async def commands(self) -> list[Command]:
        """A80: what this session's own CLI reported as it started."""
        info = None
        if self._client is not None:
            # A CLI that did not come up has reported nothing.
            with contextlib.suppress(CLIConnectionError):
                info = await self._client.get_server_info()
        rows = (info or {}).get("commands")
        return slash.offered(rows if isinstance(rows, list) else [], in_terminal=False)

    async def command(self, name: str, argument: str | None, block_id: str) -> None:
        """A27: the CLI interprets its own commands, so the text is the turn."""
        if self._down:
            await self._make_ready()
        await self.send(slash.line(await self.commands(), name, argument), block_id=block_id)

    async def rename_session(self, name: str) -> bool:
        """Ask the CLI to rename the session it runs; whether it took the request (A55).

        The stream-json protocol has a `rename_session` control request, which, as
        far as the CLI's source reads, runs its whole routine: the `custom-title`
        row, the `agent-name` row the prompt bar reads and its own record of the
        name. Nothing here has run it. The Python SDK has no method for it, so it
        goes through the client's private query object, which is why a missing
        attribute or a refusal is an answer and not an error: the caller writes
        the row itself. `session_id` makes the CLI refuse if it has moved to
        another session since (`/clear`).
        """
        send = getattr(getattr(self._client, "_query", None), "_send_control_request", None)
        if send is None:
            return False
        request = {
            "subtype": "rename_session",
            "title": name,
            "source": "host",
            "session_id": self._translator.session_id or self.channel.session.session_id,
        }
        try:
            await send(request, timeout=RENAME_TIMEOUT)
        except Exception as exc:
            log.warning("claude rename request failed", error=type(exc).__name__)
            return False
        return True

    async def apply_settings(
        self,
        model: str | None,
        permission_mode: str | None,
        effort: str | None,
        speed: SpeedSetting = UNSET,
    ) -> None:
        if speed is not UNSET:
            # Claude advertises no speed tiers, so the hub refuses one long
            # before it reaches here; anything that arrives is a bug, not a
            # setting to apply silently.
            raise RcError("unsupported", "claude has no speed tiers")
        client = self._client
        if model is not None and model != self._model:
            self._model = model
            if client is not None:
                with contextlib.suppress(Exception):
                    await client.set_model(None if model == DEFAULT_MODEL_ID else model)
        if permission_mode is not None and permission_mode != self._permission_mode:
            self._permission_mode = permission_mode
            if client is not None:
                with contextlib.suppress(Exception):
                    await client.set_permission_mode(permission_mode)  # type: ignore[arg-type]
        if effort is not None and effort != self._effort:
            self._effort = effort
            # Where the CLI does not take it now, the next message sees to it (`_make_ready`).
            await self._apply_effort()

    # ------------------------------------------------------- prompts to user

    async def _can_use_tool(
        self, tool_name: str, tool_input: dict[str, Any], context: ToolPermissionContext
    ) -> PermissionResultAllow | PermissionResultDeny:
        if tool_name == QUESTION_TOOL:
            return await self._ask_question(tool_input)
        if tool_name == PLAN_TOOL:
            return await self._ask_plan(tool_name, tool_input, context)
        if reads_session_file(self.channel.session.session_id, tool_name, tool_input):
            # A49: an attachment the prompt named, which is the session's own.
            return PermissionResultAllow()
        return await self._ask_approval(tool_name, tool_input, context)

    async def _wait_for(self, request_id: str, timeout: float) -> dict[str, Any] | None:
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except TimeoutError:
            return None
        except asyncio.CancelledError:
            # Our own future being cancelled means "no answer"; being cancelled
            # from outside means shutdown, which must propagate.
            if future.cancelled() and not self._closed:
                return None
            # The CLI withdrew the request, which happens when something on this
            # machine decided the permission for us. Record it so the card does
            # not just expire without explanation.
            self._resolved_locally = True
            raise
        finally:
            self._pending.pop(request_id, None)

    async def _ask_approval(
        self, tool_name: str, tool_input: dict[str, Any], context: ToolPermissionContext
    ) -> PermissionResultAllow | PermissionResultDeny:
        title = context.title or tool_title(tool_name, tool_input, self._cwd)
        base: dict[str, Any] = {
            "tool": tool_name,
            "tool_kind": tool_kind(tool_name),
            "title": title,
            **approval_reason(described(tool_name, tool_input.get("description")), title),
            "input": tool_input,
            "options": _approval_options(),
        }
        decision = await self._decide(base, "deny")
        if decision is None:
            return PermissionResultDeny(message="No response from the remote user; denied.")
        option_id, message = decision
        if option_id == "deny":
            return PermissionResultDeny(message=message or "Denied remotely.")
        if option_id == "allow_session":
            return PermissionResultAllow(
                updated_permissions=[
                    PermissionUpdate(
                        type="addRules",
                        rules=[PermissionRuleValue(tool_name=tool_name)],
                        behavior="allow",
                        destination="session",
                    )
                ]
            )
        return PermissionResultAllow()

    async def _ask_plan(
        self, tool_name: str, tool_input: dict[str, Any], context: ToolPermissionContext
    ) -> PermissionResultAllow | PermissionResultDeny:
        """A plan to approve (A54): the card Claude Code's own dialog has, on the phone."""
        source = plan_text(tool_input) or plan_from_file(tool_input)
        if source is None:
            return await self._ask_approval(tool_name, tool_input, context)
        plan, truncated = fit_plan(source)
        base = {
            "tool": tool_name,
            "tool_kind": tool_kind(tool_name),
            **plan_fields(plan, truncated),
        }
        decision = await self._decide(base, KEEP)
        if decision is None:
            return PermissionResultDeny(message="No response from the remote user; denied.")
        option_id, message = decision
        outcome = verdict(option_id, message, truncated)
        if outcome["behavior"] == "deny":
            return PermissionResultDeny(message=outcome["message"], interrupt=outcome["interrupt"])
        mode = outcome["mode"]
        self._permission_mode = mode
        await self.channel.set_meta(permission_mode=mode)
        return PermissionResultAllow(
            updated_permissions=[PermissionUpdate(type="setMode", mode=mode, destination="session")]
        )

    async def _decide(self, base: dict[str, Any], fallback: str) -> tuple[str, str | None] | None:
        """Raise an approval block and wait for the person's choice.

        None when nobody answered. An option id the block never offered is read
        as `fallback`, the refusal, and never as consent; so is the refusal
        `_cancel_pending` hands over, whatever the block calls its own.
        """
        request_id = str(uuid.uuid4())
        base = {"block_id": f"approval:{request_id}", "request_id": request_id, **base}
        await self.channel.emit("approval", status="pending", **base)
        await self.channel.set_state("needs_approval")
        decision = await self._wait_for(request_id, APPROVAL_TIMEOUT)
        if decision is None:
            await self.channel.emit("approval", status="expired", **base)
            await self.channel.set_state("running")
            if self._resolved_locally:
                self._resolved_locally = False
                await self.channel.notice(
                    "warn",
                    "this machine answered the permission request before you could; "
                    "check the Claude settings on the device",
                )
            return None
        option_id = str(decision.get("option_id") or fallback)
        if option_id not in {option["id"] for option in base["options"]}:
            log.warning("unknown approval option; refusing", tool=base["tool"])
            option_id = fallback
        await self.channel.emit(
            "approval",
            status="resolved",
            decision={"option_id": option_id, "by": "remote"},
            **base,
        )
        await self.channel.set_state("running")
        message = decision.get("message")
        return option_id, str(message) if message else None

    async def _ask_question(
        self, tool_input: dict[str, Any]
    ) -> PermissionResultAllow | PermissionResultDeny:
        try:
            questions = normalise_questions(tool_input)
        except ValueError as exc:
            return PermissionResultDeny(message=f"Unusable question payload: {exc}")
        request_id = str(uuid.uuid4())
        block_id = f"question:{request_id}"
        base = {"block_id": block_id, "request_id": request_id, "questions": questions}
        await self.channel.emit("question", status="pending", **base)
        await self.channel.set_state("needs_input")
        reply = await self._wait_for(request_id, APPROVAL_TIMEOUT)
        if reply is None:
            await self.channel.emit("question", status="expired", **base)
            await self.channel.set_state("running")
            return PermissionResultDeny(message="No answer from the remote user.")
        answers = reply.get("answers") or {}
        await self.channel.emit("question", status="resolved", answers=answers, **base)
        await self.channel.set_state("running")
        return PermissionResultAllow(
            updated_input={**tool_input, "answers": answers_by_prompt(questions, answers)}
        )

    def _cancel_pending(self, reason: str) -> None:
        """Resolve every outstanding approval and question as a refusal."""
        for request_id, future in list(self._pending.items()):
            if not future.done():
                future.set_result({"option_id": "deny", "message": reason, "answers": None})
            self._pending.pop(request_id, None)

    async def approve(self, request_id: str, option_id: str, message: str | None) -> bool:
        future = self._pending.get(request_id)
        if future is None or future.done():
            return False
        future.set_result({"option_id": option_id, "message": message})
        return True

    async def answer(self, request_id: str, answers: dict[str, Any]) -> bool:
        future = self._pending.get(request_id)
        if future is None or future.done():
            return False
        future.set_result({"answers": answers})
        return True
