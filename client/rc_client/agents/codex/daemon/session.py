"""One Codex thread on the shared daemon, driven as a session runner.

Everything the terminal does on this thread reaches us as ordinary
notifications, and everything we do reaches the terminal, so the only
difference from the private app-server adapter is that we neither own nor
outlive the process on the other end.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from ....attachments import (
    Attachment,
    PromptRoom,
    describe,
    discard,
    materialise,
    wire_attachments,
)
from ....errors import RcError
from ....logging_setup import logger
from ....models import UNSET, Command, SpeedSetting, now_ms
from ....sessions.channel import SessionChannel
from ....sessions.limits import LimitStop, codex_limit_windows
from ...base import undelivered
from .. import commands as slash
from .. import item_mark
from ..account import LIMITS_TIMEOUT, RATE_LIMITS
from ..echoes import Echo, EchoLog
from ..errors import CodexError
from ..models import ModelCatalog, tier_id
from ..reports import ThreadFacts
from ..translate import CodexTranslator, item_type, normalise, text_of
from . import left, missed
from .children import ChildWatch, HeldTurn, child_states
from .dialogs import DialogDesk
from .roster import CodexRoster
from .rpc import DaemonClient, NoReply
from .standing import Standing
from .threads import root_turn

log = logger("rc_client.codex.daemon.session")

APPROVAL_TIMEOUT = 300.0
OUTPUT_THROTTLE = 0.2
DRAIN_TIMEOUT = 15.0
# How long a close waits for the interrupted turn to settle before archiving
# the thread anyway (A39). Shorter than `DRAIN_TIMEOUT`: the person is closing
# the session, so the archive matters more than the last words of the turn.
CLOSE_DRAIN_TIMEOUT = 5.0
BACKFILL_ITEMS = 200
BACKFILL_PAGE = 100
# Give the daemon's full completion notification precedence over its idle status.
IDLE_SETTLE_DELAY = 0.05
COMPLETED_TURNS = 128
# Notifications that mean something has moved on this thread, so a resume the
# daemon refused before may be accepted now.
TURN_BOUNDARIES = frozenset({"turn/started", "turn/completed", "thread/status/changed"})
# What stands for the id of a turn that was met under way.
UNHEARD = "unknown:"
# How long Codex has, once the thread is joined, to ask again about the cards the last client left.
ASKED_AGAIN = 3.0


ControlCallback = Callable[[], Awaitable[None]]
TurnEndCallback = Callable[[], Awaitable[None]]
ThreadIdCallback = Callable[[str], Awaitable[None]]
# Files the runner as the one starting a thread, until the hub has it under the thread's id (A70).
StartingCallback = Callable[["CodexDaemonSession", str], contextlib.AbstractContextManager[None]]


def archived_refusal(message: str) -> bool:
    """Whether Codex refused a resume because the thread is archived (A39).

    Codex answers "session <id> is archived. Run `codex unarchive <id>` …", and
    the word is the only signal there is: the error code is the same one an
    unresumable young thread gets.
    """
    return "archived" in message.lower()


class CodexDaemonSession:
    """A session runner backed by one thread inside the shared daemon."""

    agent = "codex"

    def __init__(
        self,
        channel: SessionChannel,
        client: DaemonClient,
        *,
        cwd: str,
        catalog: ModelCatalog,
        model: str | None = None,
        permission_mode: str | None = None,
        effort: str | None = None,
        speed: str | None = None,
        thread_id: str | None = None,
        thread_config: dict[str, Any] | None = None,
        created_here: bool | None = None,
        on_turn_end: TurnEndCallback | None = None,
        on_control_change: ControlCallback | None = None,
        on_thread_id: ThreadIdCallback | None = None,
        on_closing: ThreadIdCallback | None = None,
        starting: StartingCallback | None = None,
    ) -> None:
        self.channel = channel
        self._client = client
        self._cwd = cwd
        self._catalog = catalog
        self._model = model
        self._permission_mode = permission_mode or "on-request"
        self._effort = effort
        self._speed = speed
        self._thread_id = thread_id
        self._thread_config = thread_config
        self._sandbox: dict[str, Any] | None = None
        self._on_turn_end = on_turn_end
        self._on_control_change = on_control_change
        self._on_thread_id = on_thread_id
        self._on_closing = on_closing
        self._starting = starting
        self._translator = CodexTranslator(cwd=cwd, mirror_user_messages=True)
        self._turn_id: str | None = None
        # The turn that the one under way is a part of: another one for a review.
        self._root_turn_id: str | None = None
        self._completed_turn_ids: deque[str] = deque(maxlen=COMPLETED_TURNS)
        self._turn_started_at = 0
        self._interrupting = False
        # The subagents this thread spawned, and the completion its own turn
        # reported while they were still working.
        self._children = ChildWatch()
        self._roster = CodexRoster()
        self._held: HeldTurn | None = None
        self._turn_epoch = 0
        self._activity_epoch = 0
        self._notification_lock = asyncio.Lock()
        self._start_requests = 0
        self._turn_done = asyncio.Event()
        self._turn_done.set()
        self.turn_began = asyncio.Event()
        self.turn_began.set()
        self._dialogs = DialogDesk(
            channel,
            cwd=cwd,
            busy=lambda: self.busy,
            pending_change=self._translator.pending_change,
        )
        self._last_output_flush: dict[str, float] = {}
        self._echoes = EchoLog()
        self._last_item_id: str | None = None
        self._standing = Standing()
        # Whether Codex lists what is in the thread, which the next client
        # catches up from (A86).
        self._listed = False
        # Whether this runner is where the thread is. It is not when the thread
        # has gone on since the last client stopped, until it has caught up with
        # it. Then when Codex was last heard, and the task that catches up (A86).
        self._caught_up = asyncio.Event()
        self._caught_up.set()
        self._heard_until: int | None = None
        self.joining: asyncio.Task[None] | None = None
        self._subscribed = False
        # Whether a resume has already been refused for this thread. A thread
        # with no rollout refuses every time, and asking again on each message
        # and each notification puts a failed round trip in front of them.
        self._resume_refused = False
        self._terminal_seen = False
        self._terminal_holds = False
        self._terminal_spoke = False
        self._local_turn = False
        # What started the turn this device is about to run: `remote` for a
        # person's message, `resume` for the scheduler's prompt (A35).
        self._trigger = "remote"
        self._created_here = thread_id is None if created_here is None else created_here

    # ------------------------------------------------------------- accessors

    @property
    def thread_id(self) -> str | None:
        return self._thread_id

    @property
    def terminal_seen(self) -> bool:
        """Whether a terminal was seen in this thread since `terminal_left` last unsaid it."""
        return self._terminal_seen

    @property
    def terminal_holds(self) -> bool:
        """Whether a terminal is in this thread now, as far as anyone can tell."""
        return self._terminal_holds

    @property
    def local_turn(self) -> bool:
        """Whether the turn running right now is one this device started."""
        return self._local_turn and self.busy

    @property
    def created_here(self) -> bool:
        return self._created_here

    @property
    def busy(self) -> bool:
        """Whether this session is working: its own turn, or a subagent's.

        It counts as working until it has caught up with the thread (A86), so
        that a message joins the turn there, or waits, and starts no second one.
        """
        working = self._turn_id is not None or self._held is not None
        return working or self._start_requests > 0 or self.behind

    @property
    def activity_epoch(self) -> int:
        """Invalidate an index snapshot when live activity overtakes its read."""
        return self._activity_epoch

    @property
    def supports_steer(self) -> bool:
        return True

    def claim_terminal(self) -> None:
        """Record a terminal in this thread from evidence no scan can give.

        A thread another client has just opened or resumed belongs to whoever
        opened it, and the process scan may not see that TUI at all: it can be
        younger than the scan, or running in a directory of its own.
        """
        self._terminal_seen = True
        self._terminal_holds = True
        self._terminal_spoke = True

    def terminal_present(self, present: bool) -> bool:
        """Fold one process scan into what we believe about the terminal.

        Evidence gathered since the last scan outranks the scan: the TUI that
        typed, opened or resumed this thread may be standing in a directory
        where no process the scan can attribute to it is to be found. Answers
        with what the thread now believes, which is what the caller shares out
        between the threads competing for the same terminal.
        """
        if self._terminal_spoke:
            self._terminal_spoke = False
            self._terminal_holds = True
        else:
            self._terminal_holds = present
        return self._terminal_holds

    def terminal_left(self) -> None:
        """A complete scan found no TUI in this thread's directory: unsay the terminal seen (A70).

        Only that: a claim lost to another thread in the same directory, or a
        scan that could not finish, says nothing about whether the terminal
        left. A TUI that comes back to a thread this device started proves
        itself again, as the first one had to.
        """
        if not self._terminal_holds:
            self._terminal_seen = False

    async def _control_changed(self) -> None:
        if self._on_control_change is not None:
            await self._on_control_change()

    # ------------------------------------------------------------- lifecycle

    @property
    def subscribed(self) -> bool:
        return self._subscribed

    async def start(self) -> None:
        if self._thread_id is None:
            await self._start_thread()
        else:
            await self.resubscribe()

    async def _start_thread(self) -> None:
        params: dict[str, Any] = {"cwd": self._cwd, "approvalPolicy": self._permission_mode}
        if self._model:
            params["model"] = self._model
        if self._thread_config:
            params["config"] = self._thread_config
        wanted_speed = self._speed
        result = await self._client.request("thread/start", params)
        thread = result.get("thread") or {}
        thread_id = str(thread.get("id") or "")
        if not thread_id:
            raise RcError("agent_unavailable", "the codex daemon did not return a thread id")
        self._thread_id = thread_id
        self._subscribed = True
        # Until the hub has the session under the thread's id, what Codex says
        # about the thread must still reach this runner (A70).
        filing = (
            self._starting(self, thread_id)
            if self._starting is not None
            else contextlib.nullcontext()
        )
        with filing:
            await self._settle_new_thread(result, thread_id, wanted_speed)

    async def _settle_new_thread(
        self, result: dict[str, Any], thread_id: str, wanted_speed: str | None
    ) -> None:
        self._adopt_settings(result)
        if wanted_speed is not None and wanted_speed != self._speed:
            # `thread/start` accepts `serviceTier` and ignores it: the tier is a
            # thread setting, so a new session asks for it once the thread is up.
            self._speed = wanted_speed
            await self._client.request(
                "thread/settings/update", {"threadId": thread_id, "serviceTier": wanted_speed}
            )
        # A thread whose tier came from the user's own Codex configuration is
        # already faster than the session says it is.
        await self.channel.set_meta(speed=self._speed)
        if self._on_thread_id is not None:
            await self._on_thread_id(thread_id)

    async def try_resume(self) -> bool:
        """Resume, unless we already know the daemon will refuse.

        The refusal is remembered until something could have changed it — a
        turn boundary on this thread, or a turn this device has just started —
        so an unresumable thread costs one failed request per turn rather than
        one per message and one per notification.
        """
        if self._subscribed:
            return True
        if self._resume_refused:
            return False
        return await self.resubscribe()

    def resume_again(self) -> None:
        """Something happened on this thread; a refused resume is worth retrying."""
        self._resume_refused = False

    async def resubscribe(self) -> bool:
        """Resume the thread and catch up on anything we missed while away.

        A thread the terminal created moments ago has no rollout until its first
        turn starts, and the daemon refuses to resume it until then. That is not
        a failure: the thread is loaded, `turn/start` already works on it, and
        the subscription is taken the moment the rollout exists.
        """
        thread_id = self._thread_id
        if thread_id is None:
            return False
        result = await self._resume_thread(thread_id, self._resume_params(thread_id))
        if result is None:
            self._subscribed = False
            self._resume_refused = True
            return False
        self._subscribed = True
        self._resume_refused = False
        self._adopt_settings(result)
        await self.backfill()
        return True

    def _resume_params(self, thread_id: str) -> dict[str, Any]:
        params: dict[str, Any] = {"threadId": thread_id, "excludeTurns": True}
        if self._thread_config and self._created_here:
            # Never rewrite the configuration of a thread somebody else started:
            # a `config` on resume applies to the thread, not to our view of it.
            params["config"] = self._thread_config
        return params

    async def _resume_thread(self, thread_id: str, params: dict[str, Any]) -> dict[str, Any] | None:
        """`thread/resume`, unarchiving the thread first when that is what it wants.

        A session the person closed is archived in Codex (A39), and Codex
        refuses to resume an archived thread by name — `codex unarchive` is what
        it tells a person to run. Writing to a closed session is what brings it
        back (A15), so the unarchive belongs to the same step.
        """
        try:
            return await self._client.request("thread/resume", params)
        except RcError as exc:
            if not archived_refusal(exc.message):
                log.info("codex thread not resumable yet", error=exc.message[:120])
                return None
        try:
            await self._client.request("thread/unarchive", {"threadId": thread_id})
            return await self._client.request("thread/resume", params)
        except RcError as exc:
            log.warning("could not unarchive a closed codex thread", error=exc.message[:200])
            return None

    def _adopt_settings(self, result: dict[str, Any]) -> None:
        self._listed = missed.is_listed(result)
        sandbox = result.get("sandbox")
        if isinstance(sandbox, dict):
            self._sandbox = sandbox
        model = result.get("model")
        if isinstance(model, str) and model:
            self._model = model
        effort = result.get("reasoningEffort")
        if isinstance(effort, str) and effort:
            self._effort = effort
        policy = result.get("approvalPolicy")
        if isinstance(policy, str) and policy:
            self._permission_mode = policy
        if "serviceTier" in result:
            # Null is the standard speed, so the key's absence is the only thing
            # that leaves the tier alone (amendment A21).
            self._speed = tier_id(result.get("serviceTier"))

    async def publish_settings(self) -> None:
        """Publish what the thread reports about itself. The tier may be null (A21)."""
        fields: dict[str, Any] = {"speed": self._speed}
        for key, value in (
            ("model", self._model),
            ("permission_mode", self._permission_mode),
            ("effort", self._effort),
        ):
            if value is not None:
                fields[key] = value
        await self.channel.set_meta(**fields)

    async def close(self) -> None:
        """Let go of the thread without unloading it: the terminal may still be there."""
        joining = self.joining
        if joining is not None and joining is not asyncio.current_task():
            joining.cancel()
            await asyncio.gather(joining, return_exceptions=True)
        self._dialogs.cancel_all()
        thread_id = self._thread_id
        if thread_id is not None and self._subscribed and self._client.connected:
            with contextlib.suppress(RcError):
                await self._client.request("thread/unsubscribe", {"threadId": thread_id})
        self._subscribed = False

    async def shutdown(self) -> None:
        """End the thread for good (A39): stop the turn, archive it if it is ours, then let go.

        Unsubscribing alone leaves the thread loaded in the daemon with its turn
        still running, and its next word would take the session back out of the
        Archive, so the service is told first: nothing the thread says on its way
        out is a reason to adopt or revive it. A thread this device created is
        archived in Codex too, which ends it for every client. One a terminal
        started is not (A58): archiving would take it out of `codex resume`,
        which is where the person who started it will look for it.
        """
        thread_id = self._thread_id
        if thread_id is not None and self._on_closing is not None:
            await self._on_closing(thread_id)
        if self.busy:
            with contextlib.suppress(TimeoutError, RcError):
                await asyncio.wait_for(self.interrupt(), CLOSE_DRAIN_TIMEOUT)
        if thread_id is not None and self._created_here and self._client.connected:
            try:
                await self._client.request("thread/archive", {"threadId": thread_id})
            except RcError as exc:
                log.warning("codex refused to archive a closed thread", error=exc.message[:200])
        await self.close()

    # ------------------------------------------------- from client to client

    @property
    def outlives_client(self) -> bool:
        """Whether Codex goes on with the thread when this client stops, and tells the next one."""
        return self._client.outlives_us and self._listed

    @property
    def behind(self) -> bool:
        """Whether this runner has still to catch up with what the last client left (A86)."""
        return not self._caught_up.is_set()

    @property
    def subagents(self) -> frozenset[str]:
        """The threads of this session's subagents that are at work."""
        return self._children.ids

    def stop_serving(self) -> None:
        """Leave what Codex asks to the next client, and take in nothing more (A86)."""
        if not self.behind:
            self._heard_until = now_ms()
        self._dialogs.leave()

    async def expire_cards(self) -> None:
        """No client comes after this one that could answer the cards it leaves."""
        await self._dialogs.expire_unasked()

    def carried(self) -> dict[str, Any]:
        """Where the thread is, for the next client's runner to go on from (A86)."""
        translator, standing = self._translator, self._standing
        leaves = left.Left(
            **{name: getattr(self, f"_{name}") for name in left.PLAIN},
            turns_over=list(self._completed_turn_ids),
            usage=dict(translator.usage),
            reviewing=translator.reviewing,
            told=translator.told,
            children=self._children.ages(),
            subagents=self._roster.agents(),
            cards=self._dialogs.left(),
            items_over=list(standing.ended),
            items={item_id: translator.begun(item_id) for item_id in standing.under_way},
        )
        open_still = self.channel.session.turn is not None and self._held is None
        if open_still and self._turn_id is None and leaves.turns_over:
            # Codex has ended it, and this client stops before it has said so.
            leaves.turn_id = leaves.turns_over.pop()
        return left.pack(leaves)

    def take_up(self, carried: dict[str, Any]) -> None:
        """Be where the last client's runner was. `catch_up` brings it to where the thread is."""
        found = left.unpack(carried)
        for name in left.PLAIN:
            setattr(self, f"_{name}", getattr(found, name))
        self._completed_turn_ids.extend(found.turns_over)
        self._translator.usage.update(found.usage)
        self._translator.reviewing, self._translator.told = found.reviewing, found.told
        for item_id, begun in found.items.items():
            self._translator.go_on_with(item_id, begun)
        self._standing.take_up(found.items_over, found.items)
        self._children.take_up(found.children)
        self._roster.take_up(found.subagents)
        self._dialogs.take_up(found.cards)
        self._take_up_turn()
        # No other thread is left to the next client.
        self._listed = True
        self._caught_up.clear()

    def _take_up_turn(self) -> None:
        """Have the turn the apps are shown, which the session's own record tells."""
        turn = self.channel.session.turn
        if turn is None:
            self._turn_id = self._held = None
            return
        if self._turn_id is None and self._held is None:
            self._turn_id = f"{UNHEARD}{uuid.uuid4()}"
        self._translator.turn_id = self._turn_id
        self._turn_started_at = self._turn_started_at or int(turn.get("started_at") or now_ms())
        self._turn_done.clear()

    async def catch_up(self) -> None:
        """Join the thread the last client followed, and tell what it did meanwhile (A86).

        What Codex says of the thread by itself waits for the lock, or is part
        of what is read here and then not told again. Raises `RcError` while
        Codex does not let the client in.
        """
        thread_id = self._thread_id
        if thread_id is None:
            return
        async with self._notification_lock:
            connection = self._client.connections
            answer = await self._client.request("thread/resume", self._resume_params(thread_id))
            status = missed.status_of(answer)
            notices = await missed.read(self._client, thread_id, self._told(thread_id), status)
            self._subscribed, self._resume_refused = True, False
            self._adopt_settings(answer)
            for method, params in notices:
                try:
                    await self._notification(method, params)
                except Exception:
                    log.exception("a codex notice that was missed could not be taken in")
            # Nobody says again of a subagent that it is done, one begun meanwhile included.
            for child_id in await missed.at_rest(self._client, self._children.ids):
                await self._child_activity(child_id, False)
            if self._client.connections != connection:
                # Nobody else has the new one subscribed to this thread.
                raise RcError("agent_unavailable", "the connection to codex was made anew")
            self._standing.came_back()
            self._caught_up.set()
        await self.publish_settings()
        if self.busy:
            await self._control_changed()
        else:
            await self._after_turn_end()
        await self._dialogs.hear_again(ASKED_AGAIN if status == "active" else 0.0)

    def _told(self, thread_id: str) -> missed.Told:
        """How much of the thread the apps have."""
        turn_id = self._turn_id
        mark = item_mark.read(self.channel.registry, thread_id)
        over = (*self._standing.ended, self._last_item_id, mark)
        return missed.Told(
            turn="" if turn_id is not None and turn_id.startswith(UNHEARD) else turn_id,
            turns_over=frozenset(self._completed_turn_ids),
            items_over=frozenset(item_id for item_id in over if item_id),
            items_under_way=frozenset(self._standing.under_way),
            until=self._heard_until,
        )

    # -------------------------------------------------------------- backfill

    async def backfill(self) -> None:
        """Replay the items appended since the last one we published."""
        thread_id = self._thread_id
        if thread_id is None:
            return
        collected: list[dict[str, Any]] = []
        cursor: str | None = None
        # The first time, what the session was opened with is not news (A81).
        stop = self._last_item_id or item_mark.read(self.channel.registry, thread_id)
        found = False
        while len(collected) < BACKFILL_ITEMS and not found:
            params: dict[str, Any] = {
                "threadId": thread_id,
                "limit": BACKFILL_PAGE,
                "sortDirection": "desc",
            }
            if cursor:
                params["cursor"] = cursor
            try:
                page = await self._client.request("thread/items/list", params)
            except RcError as exc:
                log.warning("codex history backfill failed", error=exc.message[:200])
                return
            items = [item for item in (page.get("data") or []) if isinstance(item, dict)]
            for item in items:
                if stop is not None and str(item.get("id") or "") == stop:
                    found = True
                    break
                collected.append(item)
            cursor = page.get("nextCursor") if isinstance(page.get("nextCursor"), str) else None
            if not cursor or not items:
                break
        if stop is None and not collected:
            return
        for item in reversed(collected):
            await self._publish_item(item, completed=True, timestamp=None)

    # ---------------------------------------------------------- notifications

    async def notification(self, method: str, params: dict[str, Any]) -> None:
        self._activity_epoch += 1
        was_behind = self.behind
        async with self._notification_lock:
            if self.behind or (was_behind and method == "thread/status/changed"):
                # What is read to catch up tells of it (A86). A status is older
                # than that, and names no turn to know it by.
                return
            settled, idle = await self._notification(method, params)
            epoch = self._activity_epoch
        if settled:
            await self._after_turn_end()
        if idle:
            await self.reconcile_status(False, epoch)

    async def _notification(self, method: str, params: dict[str, Any]) -> tuple[bool, bool]:
        if method in TURN_BOUNDARIES:
            # A thread that was too young to resume has a rollout once a turn
            # has run in it, so this is where a refusal is worth retrying.
            self.resume_again()
        if not self._subscribed:
            # The thread may have just become resumable; take the subscription
            # before handling anything, so the backfill and the live stream
            # line up.
            await self.try_resume()
        if method == "turn/started":
            if (params.get("turn") or {}).get("id") not in self._completed_turn_ids:
                await self._turn_started(params)
            return False, False
        if method == "turn/completed":
            return await self._turn_completed(params), False
        if method in {"item/started", "item/completed"}:
            item = params.get("item")
            if isinstance(item, dict):
                return await self._item(item, method == "item/completed", params), False
            return False, False
        if method == "thread/settings/updated":
            await self._settings_updated(params)
            return False, False
        if method == "thread/status/changed":
            status = params.get("status")
            if isinstance(status, dict) and status.get("type") == "active":
                await self._status_changed(True)
            return False, isinstance(status, dict) and status.get("type") == "idle"
        if self._standing.has_ended(str(params.get("itemId") or "")):
            return False, False
        for emit in self._translator.notification(method, params):
            await self._apply(emit)
        return False, False

    async def _item(self, item: dict[str, Any], completed: bool, params: dict[str, Any]) -> bool:
        """An item begins or ends; whether that ended a turn its subagents held open."""
        item_id = str(item.get("id") or "")
        if self._standing.has_ended(item_id):
            return False
        if not completed and self._standing.is_told_again(item_id):
            for emit in self._translator.again(item):
                await self._apply(emit)
            return False
        stamp = params.get("completedAtMs" if completed else "startedAtMs")
        await self._publish_item(item, completed, stamp)
        if completed or item_type(item) == "userMessage":
            self._standing.ends(item_id)
        else:
            self._standing.begins(item_id)
        return await self._note_children(item, completed)

    async def _turn_started(self, params: dict[str, Any]) -> None:
        turn = params.get("turn") or {}
        turn_id = str(turn.get("id") or "")
        if not turn_id or turn_id in (self._turn_id, self._root_turn_id):
            return
        self._translator.turn_id = turn_id
        already_started = self._turn_id is not None and self._turn_id.startswith(UNHEARD)
        self._turn_id, self._root_turn_id = turn_id, root_turn(turn)
        self.turn_began.set()
        if already_started:
            return
        if self._held is not None:
            # Subagents are holding the turn open, so whatever the parent does
            # next belongs to it: one turn, from the prompt to the last child.
            return
        self._turn_started_at = now_ms()
        self._turn_done.clear()
        await self.channel.begin_turn("terminal" if not self._echoes else self._trigger)

    async def _turn_completed(self, params: dict[str, Any]) -> bool:
        if self._turn_id is None and self._held is None and self._turn_done.is_set():
            return False
        turn = params.get("turn") or {}
        completed_id = str(turn.get("id") or "")
        if completed_id and completed_id in self._completed_turn_ids:
            return False
        if (
            completed_id
            and self._turn_id is not None
            and not self._turn_id.startswith(UNHEARD)
            and completed_id not in (self._turn_id, self._root_turn_id)
        ):
            return False
        if completed_id:
            # A queued start can be pending without a turn id yet. Its old
            # completion must not finish it or invalidate its start response.
            self._completed_turn_ids.append(completed_id)
        completion: dict[str, Any] = {}
        for emit in self._translator.notification("turn/completed", params):
            if emit.kind == "turn_completed":
                completion = dict(emit.fields)
                continue
            await self._apply(emit)
        reported = str(completion.get("stop_reason") or "completed")
        stop_reason = "interrupted" if self._interrupting else reported
        self._interrupting = False
        self._turn_id = self._root_turn_id = None
        usage = dict(completion.get("usage") or self._translator.usage)
        held = self._held
        if stop_reason != "interrupted" and self._children.working:
            # Working means all of it: the agent is done and its subagents are
            # not, so nothing of the turn's end is published yet.
            self._held = HeldTurn(stop_reason, usage, completion.get("limit"))
            log.info("a codex turn waits for its subagents", agents=self._children.count)
            return False
        reported_ms = int(completion.get("duration_ms") or 0)
        duration = self._elapsed() if held is not None else reported_ms or self._elapsed()
        await self._settle_turn(stop_reason, usage, completion.get("limit"), duration)
        return True

    def _elapsed(self) -> int:
        """How long the whole turn has taken, subagents included."""
        return max(0, now_ms() - self._turn_started_at)

    async def _settle_turn(
        self, stop_reason: str, usage: dict[str, Any], limit: Any, duration: int
    ) -> None:
        """End the turn for good: everything this session started has finished."""
        await self._publish_unread(stop_reason)
        self._held = None
        self._children.forget()
        self._local_turn = False
        self._trigger = "remote"
        self._turn_epoch += 1
        self._turn_done.set()
        self._last_output_flush.clear()
        windows = await self._limit_windows(limit)
        await self.channel.end_turn(stop_reason, duration, usage or None, limit=windows)

    async def _after_turn_end(self) -> None:
        """Queue delivery may wait for more daemon notifications, outside their lock."""
        if self._on_turn_end is not None:
            await self._on_turn_end()
        await self._control_changed()

    # -------------------------------------------------------------- subagents

    async def child_activity(self, child_id: str, active: bool, epoch: int | None = None) -> None:
        """A thread this session spawned started or finished its work."""
        if not child_id or self.behind:
            return
        async with self._notification_lock:
            if epoch is not None and epoch != self._activity_epoch:
                return
            if epoch is None:
                self._activity_epoch += 1
            settled = await self._child_activity(child_id, active)
        if settled:
            await self._after_turn_end()

    async def _child_activity(self, child_id: str, active: bool) -> bool:
        self._roster.activity(child_id, active)
        await self.channel.publish_subagents(self._roster.summary())
        if self._children.note(child_id, active):
            return await self._release()
        return False

    async def child_introduced(self, child_id: str, thread: dict[str, Any]) -> None:
        """A thread this session spawned says who it is (A76)."""
        if self.behind:
            return
        async with self._notification_lock:
            self._roster.introduce(child_id, thread)
            await self.channel.publish_subagents(self._roster.summary())

    async def check_children(self) -> None:
        """Let go of subagents that have gone silent, on the scan interval."""
        if self.behind:
            return
        async with self._notification_lock:
            settled = False
            working = self._children.working
            self._roster.let_go(self._children.ids)
            await self.channel.publish_subagents(self._roster.summary())
            if self._held is not None and not working:
                settled = await self._release()
        if settled:
            await self._after_turn_end()

    async def _release(self) -> bool:
        """End the turn the subagents were holding open, now that they are done."""
        held = self._held
        if held is None or self._turn_id is not None:
            return False
        await self._settle_turn(held.stop_reason, held.usage, held.limit, self._elapsed())
        return True

    async def _note_children(self, raw: dict[str, Any], completed: bool) -> bool:
        """Read one live item for what it says about this thread's subagents.

        The daemon may never send us a child's own notifications, but the
        parent's timeline names them: this is where a session learns that work
        it started is still running.
        """
        settled = False
        item = normalise(raw)
        self._roster.item(item, completed)
        await self.channel.publish_subagents(self._roster.summary())
        for child_id, active in child_states(item, completed).items():
            settled = await self._child_activity(child_id, active) or settled
        return settled

    async def _limit_windows(self, limit: Any) -> LimitStop | None:
        """Put the window that ran out on a usage-limit stop (amendment A35).

        The turn says only that the limit was reached; the daemon knows both
        windows, and a read that fails leaves the stop without a time rather
        than turning it into an ordinary error.
        """
        if not isinstance(limit, LimitStop):
            return None
        try:
            reply = await asyncio.wait_for(self._client.request(RATE_LIMITS, {}), LIMITS_TIMEOUT)
        except (RcError, TimeoutError):
            return limit
        except Exception as exc:  # a quota read must never cost the turn's end
            log.warning("could not read the Codex quota", error=type(exc).__name__)
            return limit
        return codex_limit_windows(reply)

    async def _settings_updated(self, params: dict[str, Any]) -> None:
        settings = params.get("threadSettings")
        if not isinstance(settings, dict):
            return
        model = settings.get("model")
        effort = settings.get("effort")
        policy = settings.get("approvalPolicy")
        self._model = model if isinstance(model, str) and model else self._model
        self._effort = effort if isinstance(effort, str) and effort else self._effort
        if isinstance(policy, str) and policy:
            self._permission_mode = policy
        if "serviceTier" in settings:
            self._speed = tier_id(settings.get("serviceTier"))
        await self.publish_settings()

    async def _status_changed(self, active: bool) -> None:
        """Catch a turn that was already running when we resumed the thread."""
        if active and self._turn_id is None:
            self._turn_id = f"{UNHEARD}{uuid.uuid4()}"
            self.turn_began.set()
            if self._held is not None:
                # The subagents have kept this turn open; the thread going
                # active again is that same turn carrying on.
                return
            self._turn_started_at = now_ms()
            self._turn_done.clear()
            await self.channel.begin_turn(self._trigger if self._local_turn else "terminal")

    async def reconcile_status(self, active: bool, epoch: int) -> None:
        """Recover a lost boundary without applying an index read older than live work."""
        if self.behind:
            return
        if not active:
            if self._turn_id is None:
                return
            await asyncio.sleep(IDLE_SETTLE_DELAY)
        async with self._notification_lock:
            if epoch != self._activity_epoch or self._start_requests:
                return
            if active:
                await self._status_changed(True)
                return
            turn_id, root = self._turn_id, self._root_turn_id
        if turn_id is None or self._thread_id is None:
            return
        try:
            result = await self._client.request(
                "thread/read", {"threadId": self._thread_id, "includeTurns": True}
            )
        except RcError:
            return
        thread = result.get("thread")
        if not isinstance(thread, dict):
            return
        status = thread.get("status")
        if not isinstance(status, dict) or status.get("type") != "idle":
            return
        turns = thread.get("turns") or []
        candidates = [
            turn
            for turn in turns
            if isinstance(turn, dict)
            and (turn_id.startswith(UNHEARD) or turn.get("id") in (turn_id, root))
        ]
        if not candidates or candidates[-1].get("status") not in {
            "completed",
            "interrupted",
            "failed",
        }:
            return
        async with self._notification_lock:
            if epoch != self._activity_epoch or self._start_requests or self._turn_id != turn_id:
                return
            settled = await self._turn_completed({"turn": candidates[-1]})
        if settled:
            await self._after_turn_end()

    async def _publish_item(
        self, raw: dict[str, Any], completed: bool, timestamp: int | None
    ) -> None:
        item = normalise(raw)
        item_id = str(item.get("id") or "")
        if item_type(item) == "userMessage" and not await self._accept_user_message(item):
            return
        for emit in self._translator.item(raw, completed, timestamp):
            await self._apply(emit)
        if completed and item_id:
            self._last_item_id = item_id

    async def _accept_user_message(self, item: dict[str, Any]) -> bool:
        """Decide whether a `userMessage` item is news, and who typed it.

        The daemon echoes the prompt that started a turn on both `item/started`
        and `item/completed`, so recognising it once is not enough: the item id
        of an echo we matched stays known, and every later sighting of it — the
        second event, a backfill, a reconnect — is dropped. What is left after
        that is somebody else's message, and a `clientId` that is not one the
        daemon has stamped on an echo of ours names the terminal typing it,
        which is the only signal the daemon offers that a TUI is there.
        """
        item_id = str(item.get("id") or "")
        if self._echoes.recognised(item_id):
            return False
        client_id = str(item.get("clientId") or "")
        claimed = self._echoes.claim(item_id, text_of(item.get("content")), client_id)
        if claimed is not None:
            # A steered message is published here rather than where it was sent,
            # so it lands after the output Codex produced before reading it.
            await self._publish_steer(claimed)
            return False
        if client_id and not self._echoes.owns(client_id):
            changed = not self._terminal_holds
            self.claim_terminal()
            if changed:
                await self._control_changed()
        return True

    async def _publish_steer(self, echo: Echo) -> None:
        """Publish the `user_message` a steer has been holding back."""
        fields = echo.bubble()
        if fields is None:
            return
        if self.channel.session.control == "shared":
            fields["delivery"] = "delivered"
        await self.channel.emit("user_message", **fields)

    async def _publish_unread(self, stop_reason: str) -> None:
        """Show the steered messages this turn ended without ever reading.

        Amendment A14 puts a steered bubble where the agent took the message,
        which is nowhere at all when the turn stops first, so the turn's end is
        the last place it can be shown — and an interrupted turn says so.
        """
        for echo in self._echoes.unclaimed():
            await self._publish_steer(echo)
            if stop_reason == "interrupted":
                await self.channel.notice(
                    "warn", "the agent was stopped before it read your message"
                )

    async def _apply(self, emit: Any) -> None:
        if emit.delta:
            fields = dict(emit.fields)
            block_id = str(fields.pop("block_id"))
            delta = str(fields.pop("delta", ""))
            await self.channel.emit_delta(emit.kind, block_id, delta, **fields)
            return
        if emit.kind == "todos":
            await self.channel.publish_todos(list(emit.fields.get("items") or []))
            return
        if emit.kind == "turn_completed":
            return
        if emit.kind == "tool_call" and emit.fields.get("status") == "running":
            block_id = str(emit.fields.get("block_id") or "")
            now = time.monotonic()
            last = self._last_output_flush.get(block_id, 0.0)
            if emit.fields.get("output") and now - last < OUTPUT_THROTTLE:
                return
            self._last_output_flush[block_id] = now
        await self.channel.emit(emit.kind, **emit.fields)

    # --------------------------------------------------------------- driving

    def _inputs(self, text: str, written: list[Attachment]) -> list[dict[str, Any]]:
        """Images travel as inputs; anything else, or too large for one, is named in the prompt."""
        room = PromptRoom()
        images = [
            item for item in written if item.mime.startswith("image/") and room.take(item.size)
        ]
        others = [item for item in written if item not in images]
        prompt = describe(text, others)
        inputs: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        inputs.extend({"type": "localImage", "path": item.path} for item in images)
        return inputs

    async def send(
        self,
        text: str,
        attachments: list[dict[str, Any]] | None = None,
        source: str = "remote",
        block_id: str | None = None,
    ) -> None:
        """Publish the message, then start the turn that answers it."""
        written = materialise(self.channel.session.session_id, attachments) if attachments else []
        await self._deliver(text, self._inputs(text, written), written, source, block_id)

    async def run_prompt(self, prompt: str, shown: str, block_id: str) -> None:
        """Start a turn on a prompt the user never typed, such as `/init` (A27).

        The bubble keeps the command; the daemon's own echo of the prompt is
        recognised by `_deliver` and never becomes a second message.
        """
        await self._deliver(shown, [{"type": "text", "text": prompt}], [], "remote", block_id)

    async def _deliver(
        self,
        shown: str,
        inputs: list[dict[str, Any]],
        written: list[Attachment],
        source: str,
        block_id: str | None,
    ) -> None:
        thread_id = self._thread_id
        if thread_id is None:
            raise RcError("agent_unavailable", "the codex thread is not connected")
        fields: dict[str, Any] = {
            "block_id": block_id or f"user:{uuid.uuid4()}",
            "text": shown,
            "source": source,
        }
        if written:
            fields["attachments"] = wire_attachments(written)
        if self.channel.session.control == "shared":
            fields["delivery"] = "delivered"
        # The message goes out before any request does: everything below is a
        # round trip to the daemon, and the apps have drawn this bubble already.
        await self.channel.emit("user_message", **fields)
        subscribed = await self.try_resume()
        evicted = self._echoes.remember(Echo(str(inputs[0]["text"])))
        if evicted is not None:
            await self._publish_steer(evicted)
        self._local_turn = True
        self._trigger = source
        self._turn_started_at = now_ms()
        params: dict[str, Any] = {
            "threadId": thread_id,
            "input": inputs,
            "approvalPolicy": self._permission_mode,
        }
        if self._model:
            params["model"] = self._model
        effort = self._catalog.clamp_effort(self._model, self._effort)
        if effort:
            params["effort"] = effort
        epoch = self._turn_epoch
        self._activity_epoch += 1
        self._start_requests += 1
        self._turn_done.clear()
        connected = self._client.connected
        try:
            result = await self._client.request("turn/start", params)
        except RcError as exc:
            self._local_turn = False
            if self._turn_id is None and self._held is None:
                self._turn_done.set()
            # Without a refusal of Codex's own it may have the message.
            if isinstance(exc, CodexError) or not connected:
                await self.channel.notice("warn", undelivered(exc))
            raise
        finally:
            self._start_requests -= 1
        if not subscribed:
            # The rollout exists once a turn has started, so this is the first
            # moment a thread created in the terminal can be subscribed to.
            # When the resume above worked there is nothing left to do here.
            self.resume_again()
            await self.try_resume()
        turn = result.get("turn") or {}
        async with self._notification_lock:
            if epoch == self._turn_epoch:
                await self._turn_started({"turn": {"id": str(turn.get("id") or uuid.uuid4())}})
        # A thread with no terminal is `remote` while this turn runs.
        await self._control_changed()

    async def steer(self, text: str, block_id: str | None = None) -> bool:
        return await self.steer_with_attachments(text, [], block_id)

    async def steer_with_attachments(
        self, text: str, attachments: list[dict[str, Any]], block_id: str | None = None
    ) -> bool:
        """Steer the running turn with the message as `send` would start one.

        `turn/steer` takes the inputs `turn/start` takes, so images travel as
        inputs and other files are named in the prompt here too. Files Codex
        never got, because it refused the steer, are taken back: the hub
        queues the message instead, and its files are written again then.
        """
        thread_id = self._thread_id
        turn_id = self._turn_id
        if thread_id is None or turn_id is None or turn_id.startswith(UNHEARD):
            return False
        written = materialise(self.channel.session.session_id, attachments) if attachments else []
        inputs = self._inputs(text, written)
        try:
            await self._client.request(
                "turn/steer",
                {"threadId": thread_id, "expectedTurnId": turn_id, "input": inputs},
            )
        except RcError:
            discard(written)
            return False
        # Amendment A14: the bubble waits for Codex's echo of this prompt, which
        # arrives at the step that reads it. The apps hold their optimistic row
        # under the same block id until then.
        echo = Echo(
            str(inputs[0]["text"]),
            block_id or f"user:{uuid.uuid4()}",
            shown=text,
            attachments=tuple(wire_attachments(written)),
        )
        evicted = self._echoes.remember(echo)
        if evicted is not None:
            await self._publish_steer(evicted)
        return True

    async def interrupt(self) -> bool:
        thread_id = self._thread_id
        if self.behind and self._turn_id is not None and self._turn_id.startswith(UNHEARD):
            await self._hear_which_turn()
        turn_id = self._turn_id
        if thread_id is None:
            return False
        if turn_id is None:
            return await self._interrupt_held()
        self._interrupting = True
        await self.channel.set_state("running", "interrupting")
        self._dialogs.deny_all()
        if not turn_id.startswith(UNHEARD):
            try:
                await self._client.request(
                    "turn/interrupt", {"threadId": thread_id, "turnId": turn_id}
                )
            except RcError:
                log.warning("codex interrupt was rejected; waiting for the turn to settle")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._turn_done.wait(), timeout=DRAIN_TIMEOUT)
        return True

    async def _hear_which_turn(self) -> None:
        """Wait to catch up with the thread, which alone tells which turn is under way (A86).

        Until then there is nothing that Codex could be told to stop, so a Stop that has waited
        for long enough has not been carried out, and says so.
        """
        try:
            await asyncio.wait_for(self._caught_up.wait(), CLOSE_DRAIN_TIMEOUT)
        except TimeoutError:
            raise RcError("timeout", "codex has not answered yet; try again in a moment") from None

    async def _interrupt_held(self) -> bool:
        """Stop a turn its subagents were holding open.

        The parent's own turn is already over, so there is nothing on this
        thread for `turn/interrupt` to stop; the subagents run in threads of
        their own that the person never sees. Ending the turn is what the stop
        button means here, and the children are let go with it.
        """
        async with self._notification_lock:
            held = self._held
            if held is None:
                return False
            await self.channel.set_state("running", "interrupting")
            self._dialogs.deny_all()
            await self._settle_turn("interrupted", held.usage, held.limit, self._elapsed())
        await self._after_turn_end()
        return True

    # -------------------------------------------------------------- commands

    def facts(self) -> ThreadFacts:
        """What `/status` reports, all of it already known to this session."""
        return ThreadFacts(
            cwd=self._cwd,
            model=self._model,
            effort=self._effort,
            speed=self._speed,
            permission_mode=self._permission_mode,
            sandbox=self._sandbox,
            usage=dict(self._translator.usage),
        )

    async def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        return await self._client.request(method, params)

    async def commands(self) -> list[Command]:
        return slash.listing()

    async def command(self, name: str, argument: str | None, block_id: str) -> None:
        await slash.run(self, name, argument, block_id)

    async def apply_settings(
        self,
        model: str | None,
        permission_mode: str | None,
        effort: str | None,
        speed: SpeedSetting = UNSET,
    ) -> None:
        thread_id = self._thread_id
        params: dict[str, Any] = {"threadId": thread_id} if thread_id else {}
        if model is not None:
            self._model = model
            params["model"] = model
        if permission_mode is not None:
            self._permission_mode = permission_mode
            params["approvalPolicy"] = permission_mode
        if effort is not None:
            self._effort = effort
            clamped = self._catalog.clamp_effort(self._model, effort)
            if clamped:
                params["effort"] = clamped
        if speed is not UNSET:
            # Null is what takes the thread back to the standard tier; the
            # daemon then reports the tier as `default`, which reads as null.
            self._speed = speed
            params["serviceTier"] = speed
        if thread_id is None or len(params) < 2:
            return
        await self._client.request("thread/settings/update", params)

    # ------------------------------------------------------- prompts to user

    async def server_request(self, request_id: Any, method: str, params: dict[str, Any]) -> Any:
        if not self._dialogs.shows(request_id, method, params):
            # A new card goes below everything that was said before it, which has the lock first.
            async with self._notification_lock:
                if self.behind:
                    raise NoReply("the thread was never caught up with")
        return await self._dialogs.request(request_id, method, params)

    async def resolved_elsewhere(self, request_id: Any) -> None:
        async with self._notification_lock:
            # The card it is about may wait for the lock too, and was first.
            pass
        await self._dialogs.resolved_elsewhere(request_id)

    async def approve(self, request_id: str, option_id: str, message: str | None) -> bool:
        return await self._dialogs.approve(request_id, option_id, message)

    async def answer(self, request_id: str, answers: dict[str, Any]) -> bool:
        return await self._dialogs.answer(request_id, answers)
