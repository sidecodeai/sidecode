"""Everything the daemon asks a person, for one thread.

Approvals and questions arrive as JSON-RPC *requests* that stay open until
somebody answers, and they fan out to every client subscribed to the thread, so
the terminal may answer one before we do. Keeping that waiting in its own object
keeps the turn stream in `session.py` free of it.

A card outlives the client that shows it (A86). The client leaves the request
unanswered as it stops, and Codex sends it again to the next one that resumes
the thread. That one has the card already, and knows by the item it is about
that it is the same: the apps see nothing of it, and an answer to the card that
came first is given then.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from ....errors import RcError
from ....events import approval_reason, fits_input
from ....logging_setup import logger
from ....sessions.channel import SessionChannel
from ..prompts import answers_payload, question_blocks, shown_answers
from . import approvals
from .rpc import NoReply

log = logger("rc_client.codex.daemon.dialogs")

APPROVAL_TIMEOUT = 300.0
QUESTION_METHOD = "item/tool/requestUserInput"
# An MCP server asking for a person's word, which Codex 0.163 also uses for the
# approval of an MCP tool call. Only a terminal can answer one today.
ELICITATION_METHOD = "mcpServer/elicitation/request"
# How often a wait for Codex to ask again looks at the cards.
POLL = 0.05

ChangeLookup = Callable[[str], dict[str, Any]]
BusyCheck = Callable[[], bool]
Kind = Literal["approval", "question"]
# What a session with an open card waits for.
WAITS: dict[Kind, Literal["needs_approval", "needs_input"]] = {
    "approval": "needs_approval",
    "question": "needs_input",
}
# What a request is given in place of an answer when it is left to the next client.
LEFT: dict[str, Any] = {"left": True}


def presents(method: str) -> bool:
    """Whether the apps can show this request to a person, which is the only answer they have."""
    return method in approvals.APPROVAL_METHODS or method == QUESTION_METHOD


def elicitation_decline() -> dict[str, Any]:
    """The result that declines an MCP elicitation, the one answer needing no person.

    Codex types the result as `action` plus a nullable `content` and `_meta`
    (`McpServerElicitationRequestResponse`); a decline carries no content.
    """
    return {"action": "decline", "content": None, "_meta": None}


def _asked_to_run(params: dict[str, Any], cwd: str) -> dict[str, Any]:
    """The `input` of a command approval.

    `command_actions` is the command over again, taken apart. Where there is no room for both it
    goes, so that a person sees all of a command they could be shown whole, and one that is too
    long by itself is cut for its own length alone.
    """
    asked = {"command": str(params.get("command") or ""), "cwd": str(params.get("cwd") or cwd)}
    both = {**asked, "command_actions": list(params.get("commandActions") or [])}
    return both if fits_input(both) else asked


def approval_block(method: str, params: dict[str, Any], cwd: str) -> dict[str, Any]:
    """The tool identity, title and `input` an approval card carries (A11 5.7)."""
    if method == approvals.COMMAND_METHOD:
        command = str(params.get("command") or "")
        return {
            "tool": "shell",
            "tool_kind": "shell",
            "title": (command.splitlines()[0][:200] if command else "run a command"),
            "input": _asked_to_run(params, cwd),
        }
    if method == approvals.FILE_CHANGE_METHOD:
        return {
            "tool": "apply_patch",
            "tool_kind": "edit",
            "title": str(params.get("grantRoot") or "apply a patch"),
            "input": {
                "grant_root": str(params.get("grantRoot") or ""),
                "reason": str(params.get("reason") or ""),
            },
        }
    return {
        "tool": "permissions",
        "tool_kind": "other",
        "title": str(params.get("reason") or "additional permissions"),
        "input": {
            "reason": str(params.get("reason") or ""),
            "cwd": str(params.get("cwd") or cwd),
            "permissions": params.get("permissions") or {},
        },
    }


def fallback_decisions(method: str) -> tuple[str, ...]:
    """What a prompt offers when the daemon sends no `availableDecisions`."""
    if method == approvals.FILE_CHANGE_METHOD:
        return approvals.FILE_CHANGE_DECISIONS
    if method == approvals.PERMISSIONS_METHOD:
        return approvals.PERMISSION_DECISIONS
    return (approvals.ACCEPT, approvals.CANCEL)


def subject_of(params: dict[str, Any]) -> tuple[str, str]:
    """What a request is about: the item, and the part of it that is approved by itself."""
    return str(params.get("itemId") or ""), str(params.get("approvalId") or "")


@dataclass(slots=True)
class Card:
    """One request a person is asked to decide, and the block that shows it."""

    method: str
    subject: tuple[str, str]
    block: dict[str, Any]
    daemon_id: Any
    reply: asyncio.Future[dict[str, Any]]
    # Whether Codex waits for this client's answer. For a card that the last
    # client left it does not before it has asked this one.
    raised: bool = True

    @property
    def request_id(self) -> str:
        return str(self.block["request_id"])

    @property
    def kind(self) -> Kind:
        return "question" if self.method == QUESTION_METHOD else "approval"

    def is_about(self, daemon_id: Any, method: str, subject: tuple[str, str]) -> bool:
        """Whether a request is the one this card shows, asked again.

        Codex counts its requests anew when it starts, so the number says it
        only where a request names no item.
        """
        if self.method != method or self.subject != subject:
            return False
        return bool(subject[0]) or self.daemon_id == daemon_id


def _future() -> asyncio.Future[dict[str, Any]]:
    return asyncio.get_running_loop().create_future()


class DialogDesk:
    """The open approvals and questions of one thread, and how they end."""

    def __init__(
        self,
        channel: SessionChannel,
        *,
        cwd: str,
        busy: BusyCheck,
        pending_change: ChangeLookup,
    ) -> None:
        self._channel = channel
        self._cwd = cwd
        self._busy = busy
        self._pending_change = pending_change
        self._cards: dict[str, Card] = {}
        # Whether the requests have been left to the next client (A86).
        self._left = False

    # ------------------------------------------------------------- inbound

    async def request(self, daemon_id: Any, method: str, params: dict[str, Any]) -> Any:
        if not presents(method):
            # Whatever else the daemon asks was meant for another client, and an
            # error from here would answer it for them.
            raise NoReply(f"the apps cannot answer {method}")
        if self._left:
            raise NoReply("left to the next client")
        card = self._asked_before(daemon_id, method, params)
        known = card is not None
        if card is None:
            card = self._card(daemon_id, method, params)
        card.daemon_id, card.raised = daemon_id, True
        try:
            if not known:
                await self._show(card)
            outcome = await self._outcome(card)
            conclude = self._answered if card.kind == "question" else self._decided
            result = await conclude(card, params, outcome)
        except BaseException:
            if not self._left:
                self._cards.pop(card.request_id, None)
            raise
        self._cards.pop(card.request_id, None)
        return result

    async def resolved_elsewhere(self, daemon_id: Any) -> None:
        """`serverRequest/resolved`: somebody else answered this prompt first."""
        for card in self._cards.values():
            if card.raised and card.daemon_id == daemon_id and not card.reply.done():
                card.reply.set_result({"elsewhere": True})
                return

    # ------------------------------------------------------------ outbound

    async def approve(self, request_id: str, option_id: str, message: str | None) -> bool:
        card = self._open(request_id, "approval")
        if card is None:
            return False
        if option_id not in {option["id"] for option in card.block["options"]}:
            # PROTOCOL 6.3: an id the block never offered, `elsewhere` included,
            # is a bad request rather than a quiet refusal of the tool call.
            raise RcError("bad_request", f"this approval does not offer {option_id}")
        card.reply.set_result({"option_id": option_id, "message": message})
        return True

    async def answer(self, request_id: str, answers: dict[str, Any]) -> bool:
        card = self._open(request_id, "question")
        if card is None:
            return False
        card.reply.set_result({"answers": answers})
        return True

    def deny_all(self) -> None:
        """Stop waiting on every prompt, refusing each: the turn is being stopped."""
        for card in self._cards.values():
            if not card.reply.done():
                card.reply.set_result({"option_id": approvals.DENY, "answers": None})

    def cancel_all(self) -> None:
        for card in self._cards.values():
            card.reply.cancel()
        self._cards.clear()

    def _open(self, request_id: str, kind: Kind) -> Card | None:
        card = self._cards.get(request_id)
        return card if card is not None and card.kind == kind and not card.reply.done() else None

    # ----------------------------------------------- from client to client

    def leave(self) -> None:
        """Stop waiting, and answer nothing: every request is the next client's (A86)."""
        self._left = True
        for card in self._cards.values():
            if card.reply.done():
                continue
            waiting, card.reply, card.raised = card.reply, _future(), False
            waiting.set_result(LEFT)

    def left(self) -> list[dict[str, Any]]:
        """The open cards as JSON values, each with the answer that Codex has still to get."""
        return [
            {
                "method": card.method,
                "subject": list(card.subject),
                "block": card.block,
                "daemon_id": card.daemon_id,
                "answer": _given(card.reply),
            }
            for card in self._cards.values()
        ]

    def take_up(self, cards: list[dict[str, Any]]) -> None:
        """Have the cards the last client left; Codex asks about each of them again.

        One that cannot be read is no card: the apps show it until the turn ends.
        """
        for packed in cards:
            try:
                item, part = packed["subject"]
                card = Card(
                    method=str(packed["method"]),
                    subject=(str(item), str(part)),
                    block=dict(packed["block"]),
                    daemon_id=packed.get("daemon_id"),
                    reply=_future(),
                    raised=False,
                )
                request_id = card.request_id
                if packed.get("answer"):
                    card.reply.set_result(dict(packed["answer"]))
            except (KeyError, TypeError, ValueError):
                log.warning("a card the last client left could not be read")
                continue
            self._cards[request_id] = card

    def shows(self, daemon_id: Any, method: str, params: dict[str, Any]) -> bool:
        """Whether the apps have the card for this request from the last client."""
        return self._asked_before(daemon_id, method, params) is not None

    async def hear_again(self, within: float) -> None:
        """Give Codex so long to ask again about what the last client left; the rest is over."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + within
        while loop.time() < deadline and not all(card.raised for card in self._cards.values()):
            await asyncio.sleep(POLL)
        await self.expire_unasked()

    async def expire_unasked(self) -> None:
        """Say of the cards nobody waits with any more that they are over."""
        over = [card for card in self._cards.values() if not card.raised]
        for card in over:
            del self._cards[card.request_id]
            await self._channel.emit(card.kind, status="expired", **card.block)
        if over:
            await self.settle()

    def _asked_before(self, daemon_id: Any, method: str, params: dict[str, Any]) -> Card | None:
        subject = subject_of(params)
        return next(
            (
                card
                for card in self._cards.values()
                if not card.raised and card.is_about(daemon_id, method, subject)
            ),
            None,
        )

    # -------------------------------------------------------------- waiting

    def _card(self, daemon_id: Any, method: str, params: dict[str, Any]) -> Card:
        """The card for a request nobody has been shown."""
        request_id = str(uuid.uuid4())
        block: dict[str, Any]
        if method == QUESTION_METHOD:
            block = {
                "block_id": f"question:{request_id}",
                "request_id": request_id,
                "questions": question_blocks(params),
            }
        else:
            block = {
                "block_id": f"approval:{request_id}",
                "request_id": request_id,
                **approval_block(method, params, self._cwd),
                "options": _options(method, params).wire(),
            }
            if method == approvals.FILE_CHANGE_METHOD:
                block.update(self._pending_change(str(params.get("itemId") or "")))
            block.update(approval_reason(params.get("reason"), block["title"]))
        card = Card(method, subject_of(params), block, daemon_id, _future())
        self._cards[request_id] = card
        return card

    async def _show(self, card: Card) -> None:
        await self._channel.emit(card.kind, status="pending", **card.block)
        await self._channel.set_state(WAITS[card.kind])

    async def _outcome(self, card: Card) -> dict[str, Any] | None:
        """What the person decided; None when nobody did in time, or the connection went."""
        if self._left:
            raise NoReply("left to the next client")
        reply, outcome = card.reply, None
        try:
            outcome = await asyncio.wait_for(reply, timeout=APPROVAL_TIMEOUT)
        except TimeoutError:
            return None
        except asyncio.CancelledError:
            if not reply.cancelled():
                raise
        if outcome is LEFT:
            raise NoReply("left to the next client")
        return outcome

    async def settle(self) -> None:
        """What the session does now that a card is decided: it may wait for another one."""
        waiting = next((card for card in self._cards.values() if not card.reply.done()), None)
        if waiting is not None:
            await self._channel.set_state(WAITS[waiting.kind])
            return
        await self._channel.set_state("running" if self._busy() else "idle")

    # ------------------------------------------------------------ approvals

    async def _decided(
        self, card: Card, params: dict[str, Any], outcome: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Show what became of an approval, and say it to Codex."""
        if outcome is not None and outcome.get("elsewhere"):
            await self._resolve(card, approvals.ELSEWHERE, "terminal")
            # Our answer would be discarded silently anyway; say nothing useful.
            return {}
        options = _options(card.method, params)
        option_id = str(outcome.get("option_id")) if outcome else approvals.DENY
        if not options.offers(option_id):
            log.warning("unknown codex approval option; denying", method=card.method)
            option_id = approvals.DENY
        await self._resolve(card, option_id, "remote", resolved=outcome is not None)
        if card.method == approvals.PERMISSIONS_METHOD:
            return approvals.permission_reply(option_id, params)
        return approvals.command_reply(options.decisions[option_id])

    async def _resolve(self, card: Card, option_id: str, by: str, resolved: bool = True) -> None:
        await self._channel.emit(
            "approval",
            status="resolved" if resolved else "expired",
            **({"decision": {"option_id": option_id, "by": by}} if resolved else {}),
            **card.block,
        )
        await self.settle()

    # ------------------------------------------------------------ questions

    async def _answered(
        self, card: Card, params: dict[str, Any], outcome: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Show what became of a question, and give Codex the answers."""
        if outcome is not None and outcome.get("elsewhere"):
            await self._channel.emit("question", status="expired", **card.block)
            await self.settle()
            return {}
        questions = card.block["questions"]
        answers = (outcome or {}).get("answers") or {}
        await self._channel.emit(
            "question",
            status="resolved" if outcome else "expired",
            **({"answers": shown_answers(questions, answers)} if outcome else {}),
            **card.block,
        )
        await self.settle()
        return {"answers": answers_payload(questions, answers)}


def _options(method: str, params: dict[str, Any]) -> approvals.ApprovalOptions:
    return approvals.build_options(params.get("availableDecisions"), fallback_decisions(method))


def _given(reply: asyncio.Future[dict[str, Any]]) -> dict[str, Any] | None:
    """The answer a card has got, when Codex may not have it yet."""
    return reply.result() if reply.done() and not reply.cancelled() else None
