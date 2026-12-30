"""Asking a deployment's policy which model an account's work is done with, or why it is not.

The project summaries (A74) and the suggested replies (A83) ask ``board/policy.py``'s ``admit``
through this. A refusal, the policy's or the model's own over the account's allowance, answers for
its account for a while, in which nobody is asked again. An account is asked about one question at
a time, whose answer goes to everybody who came while it was asked: the first one may be what makes
the account's token. The question is nobody's own, so work that ends meanwhile never leaves a token
half made.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from functools import partial

from .llm import BoardModel
from .pacing import Verdicts
from .policy import BoardPolicy, BoardRefusal


class Admissions:
    def __init__(
        self,
        policy: BoardPolicy,
        now_ms: Callable[[], int],
        *,
        refusal_seconds: int,
        closing_seconds: float,
    ) -> None:
        self._policy = policy
        self._now_ms = now_ms
        self._closing_seconds = closing_seconds
        self._refusals = Verdicts(refusal_seconds)
        #: The questions the policy is being asked, and by account the one whose answer counts.
        self._under_way: set[asyncio.Task[BoardModel]] = set()
        self._questions: dict[str, asyncio.Task[BoardModel]] = {}

    def refused(self, username: str) -> str | None:
        """Why the account was refused a moment ago, or ``None``."""
        return self._refusals.get(username, self._now_ms())

    def check(self, username: str) -> None:
        refused = self.refused(username)
        if refused is not None:
            raise BoardRefusal(refused)

    def refuse(self, username: str, refusal: BoardRefusal) -> None:
        """Have a refusal answer for the account from now on."""
        self._refusals.put(username, refusal.reason, self._now_ms())

    async def quick(self, username: str) -> str | None:
        """Why the account's work is not done now, from what the gateway holds itself."""
        return self.refused(username) or await self._policy.quick(username)

    async def recheck(self, username: str) -> None:
        """``BoardRefusal`` where ``quick`` has a reason by now, for work that has waited since it
        was admitted."""
        reason = await self.quick(username)
        if reason is not None:
            raise BoardRefusal(reason)

    async def admit(self, username: str) -> BoardModel:
        """The model the account's work is done with, or ``BoardRefusal``."""
        self.check(username)
        question = self._questions.get(username)
        if question is None:
            question = asyncio.create_task(self._policy.admit(username))
            question.add_done_callback(partial(self._answered, username))
            self._under_way.add(question)
            self._questions[username] = question
        return await asyncio.shield(question)

    def _answered(self, username: str, question: asyncio.Task[BoardModel]) -> None:
        """Take note of an answer, before anybody who waits for it has it, and even if nobody
        does. One about an account deleted since says nothing of whoever has its name now."""
        self._under_way.discard(question)
        failure = None if question.cancelled() else question.exception()
        if self._questions.get(username) is not question:
            return
        del self._questions[username]
        if isinstance(failure, BoardRefusal):
            self.refuse(username, failure)

    def forget(self, username: str) -> None:
        self._refusals.clear(username)
        self._questions.pop(username, None)

    async def close(self) -> None:
        """Let the questions under way end, if they do soon, and close the policy."""
        if self._under_way:
            _, late = await asyncio.wait(self._under_way, timeout=self._closing_seconds)
            for question in late:
                question.cancel()
            await asyncio.gather(*late, return_exceptions=True)
        closer = getattr(self._policy, "close", None)
        if closer is not None:
            await closer()
