"""The one message the assistant has prepared and is waiting for a yes on."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from .errors import LiveError

DRAFT_TTL_SECONDS = 180.0
MAX_TEXT_CHARS = 2000
MAX_SENDS_PER_CALL = 5


@dataclass
class Draft:
    draft_id: str
    session_id: str
    session_title: str
    text: str
    created_at: float
    #: Being sent: the computer has it until it answers.
    out: bool = False
    #: Cancelled while it was out: it does not wait for a yes again.
    cancelled: bool = False


class DraftBox:
    """At most one draft per call, bounded in time and in number of sends.

    The draft waits for a yes, or is out being sent. A cancel cannot call back one that is out, but
    it holds: a send that fails puts the draft back to waiting only if nobody cancelled it
    meanwhile. A newer draft replaces the one before it, wherever that is.

    Whether a spoken yes may send it is ``gate.py``'s question; this only keeps the draft.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._draft: Draft | None = None
        self.sent = 0

    def prepare(self, session_id: str, title: str, text: str) -> Draft:
        body = text.strip()
        if not body:
            raise LiveError("empty_message", "there is nothing to send")
        if len(body) > MAX_TEXT_CHARS:
            raise LiveError("message_too_long", "the message is too long to send by voice")
        if self.sent >= MAX_SENDS_PER_CALL:
            raise LiveError("send_limit", "this call has reached its limit of sent messages")
        self._draft = Draft(
            draft_id=uuid.uuid4().hex[:12],
            session_id=session_id,
            session_title=title,
            text=body,
            created_at=self._clock(),
        )
        return self._draft

    def pending(self) -> Draft | None:
        """The draft waiting for a yes."""
        draft = self._draft
        if draft is None or draft.out or draft.cancelled:
            return None
        if self._clock() - draft.created_at > DRAFT_TTL_SECONDS:
            self._draft = None
        return self._draft

    def take(self, draft_id: str) -> Draft:
        """Claim the pending draft for sending; ``went`` or ``restore`` says how that ended."""
        draft = self.pending()
        if draft is None or draft.draft_id != draft_id:
            raise LiveError("no_such_draft", "that message is no longer waiting")
        draft.out = True
        return draft

    def went(self, draft: Draft) -> None:
        """The computer took the message: a cancel meanwhile came too late."""
        self.sent += 1
        if self._draft is draft:
            self._draft = None

    def restore(self, draft: Draft) -> None:
        """The send failed: the draft waits again, unless it was cancelled or replaced meanwhile."""
        draft.out = False

    def cancel(self, draft_id: str) -> bool:
        """Drop the draft: ``True`` when it was waiting. One that is out is dropped if its send
        fails, which ``take_dropped`` then says."""
        draft = self.pending()
        if draft is not None and draft.draft_id == draft_id:
            self._draft = None
            return True
        if self._draft is not None and self._draft.draft_id == draft_id:
            self._draft.cancelled = True
        return False

    def take_dropped(self) -> bool:
        """Whether a draft cancelled while it was out has turned out not to be sent: said once."""
        draft = self._draft
        if draft is None or draft.out or not draft.cancelled:
            return False
        self._draft = None
        return True
