"""The model calls of the project summaries: on whose model, how many at once, how many an hour
(A74).

The deployment's policy (``board/policy.py``) names the model an account's work is done with, or
refuses. A piece of work asks it once, before it reads anything. A refusal, the policy's or the
model's own over the account's allowance, answers for its account for a minute, in which nobody is
asked again. A call then waits for its turn, and is checked against that, against its account's hour
and against the time its work has left only when the turn comes, because all of it may have changed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from functools import partial

from ..board.llm import BoardModel, Completion, Message, ModelFailure
from ..board.pacing import HourlyCalls, Verdicts
from ..board.policy import BoardPolicy, BoardRefusal
from ..logging import logger
from .limits import (
    CALLS_KEPT_FOR_OVERVIEWS,
    CLOSING_SECONDS,
    CONCURRENT_CALLS,
    HOURLY_CALLS_PER_ACCOUNT,
    MODEL_TIMEOUT_SECONDS,
    REFUSAL_SECONDS,
)

log = logger("rc_gateway.summaries")


class NotNow(Exception):
    """No call was made: the account has used up its hour, or the work its time."""


class ModelCalls:
    def __init__(self, policy: BoardPolicy, now_ms: Callable[[], int]) -> None:
        self._policy = policy
        self._now_ms = now_ms
        self._hourly = HourlyCalls(HOURLY_CALLS_PER_ACCOUNT)
        self._refusals = Verdicts(REFUSAL_SECONDS)
        #: The questions the policy is being asked, and by account the one whose answer counts.
        self._under_way: set[asyncio.Task[BoardModel]] = set()
        self._questions: dict[str, asyncio.Task[BoardModel]] = {}
        self._turns = asyncio.Semaphore(CONCURRENT_CALLS)
        self._conversations = asyncio.Semaphore(CONCURRENT_CALLS - CALLS_KEPT_FOR_OVERVIEWS)

    # ---- whether an account may call at all ----

    def refused(self, username: str) -> str | None:
        """Why the account was refused in the last minute, or ``None``."""
        return self._refusals.get(username, self._now_ms())

    def retry_at(self, username: str) -> int | None:
        """When the account may call again, ms, or ``None`` while its hour is not used up."""
        return self._hourly.retry_at(username, self._now_ms())

    async def admit(self, username: str) -> BoardModel:
        """The model a piece of the account's work is done with, or ``BoardRefusal``.

        An account is asked about one question at a time, whose answer goes to everybody who came
        while it was asked: the first one may be what makes the account's token. The question is
        nobody's own, so work that ends meanwhile never leaves a token half made.
        """
        self._check(username)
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
            self._refuse(username, failure)

    def _refuse(self, username: str, refusal: BoardRefusal) -> None:
        """Have a refusal answer for the account from now on."""
        self._refusals.put(username, refusal.reason, self._now_ms())

    def _check(self, username: str) -> None:
        refused = self.refused(username)
        if refused is not None:
            raise BoardRefusal(refused)

    # ---- a call ----

    async def on_conversation(
        self, username: str, model: BoardModel, messages: Sequence[Message], *, until: int
    ) -> Completion:
        async with self._conversations, self._turn(username, until):
            return await self._complete(username, model, messages)

    async def on_overview(
        self,
        username: str,
        model: BoardModel,
        messages: Sequence[Message],
        *,
        until: int,
        begun: Callable[[], None],
    ) -> Completion:
        """``begun`` is told when the turn has come and the call is made."""
        async with self._turn(username, until):
            begun()
            return await self._complete(username, model, messages)

    async def _complete(
        self, username: str, model: BoardModel, messages: Sequence[Message]
    ) -> Completion:
        """One call, over in time whatever comes back meanwhile.

        The client's own timeout counts from one byte to the next, and a provider may send blank
        lines for as long as it has no answer: such a call would keep its turn from everybody.
        """
        try:
            async with asyncio.timeout(MODEL_TIMEOUT_SECONDS):
                return await model.complete(messages)
        except BoardRefusal as refusal:
            self._refuse(username, refusal)
            raise
        except TimeoutError as exc:
            log.warning("summary model took too long", seconds=MODEL_TIMEOUT_SECONDS)
            raise ModelFailure("the summary model took too long") from exc

    @asynccontextmanager
    async def _turn(self, username: str, until: int) -> AsyncIterator[None]:
        async with self._turns:
            self._check(username)
            now = self._now_ms()
            if now > until or self._hourly.retry_at(username, now) is not None:
                raise NotNow
            self._hourly.record(username, now)
            yield

    # ---- the end ----

    def forget(self, username: str) -> None:
        self._hourly.forget(username)
        self._refusals.clear(username)
        self._questions.pop(username, None)

    async def close(self) -> None:
        """Let the questions under way end, if they do soon, and close the policy."""
        if self._under_way:
            _, late = await asyncio.wait(self._under_way, timeout=CLOSING_SECONDS)
            for question in late:
                question.cancel()
            await asyncio.gather(*late, return_exceptions=True)
        closer = getattr(self._policy, "close", None)
        if closer is not None:
            await closer()
