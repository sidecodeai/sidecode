"""The model calls of the project summaries: on whose model, how many at once, how many an hour
(A74).

The deployment's policy names the model an account's work is done with, or refuses
(``board/admission.py``). A piece of work asks it once, before it reads anything. A call then waits
for its turn, and is checked against a refusal given since, against its account's hour and against
the time its work has left only when the turn comes, because all of it may have changed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager

from ..board.admission import Admissions
from ..board.llm import BoardModel, Completion, Message, complete_within
from ..board.pacing import RecentCalls
from ..board.policy import BoardPolicy, BoardRefusal
from .limits import (
    CALLS_KEPT_FOR_OVERVIEWS,
    CLOSING_SECONDS,
    CONCURRENT_CALLS,
    HOURLY_CALLS_PER_ACCOUNT,
    MODEL_TIMEOUT_SECONDS,
    REFUSAL_SECONDS,
)


class NotNow(Exception):
    """No call was made: the account has used up its hour, or the work its time."""


class ModelCalls:
    def __init__(self, policy: BoardPolicy, now_ms: Callable[[], int]) -> None:
        self._now_ms = now_ms
        self._hourly = RecentCalls(HOURLY_CALLS_PER_ACCOUNT)
        self._admissions = Admissions(
            policy, now_ms, refusal_seconds=REFUSAL_SECONDS, closing_seconds=CLOSING_SECONDS
        )
        self._turns = asyncio.Semaphore(CONCURRENT_CALLS)
        self._conversations = asyncio.Semaphore(CONCURRENT_CALLS - CALLS_KEPT_FOR_OVERVIEWS)

    # ---- whether an account may call at all ----

    def refused(self, username: str) -> str | None:
        """Why the account was refused in the last minute, or ``None``."""
        return self._admissions.refused(username)

    def retry_at(self, username: str) -> int | None:
        """When the account may call again, ms, or ``None`` while its hour is not used up."""
        return self._hourly.retry_at(username, self._now_ms())

    async def admit(self, username: str) -> BoardModel:
        """The model a piece of the account's work is done with, or ``BoardRefusal``."""
        return await self._admissions.admit(username)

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
        """One call, over in time: one that is not would keep its turn from everybody."""
        try:
            return await complete_within(MODEL_TIMEOUT_SECONDS, model, messages, feature="summary")
        except BoardRefusal as refusal:
            self._admissions.refuse(username, refusal)
            raise

    @asynccontextmanager
    async def _turn(self, username: str, until: int) -> AsyncIterator[None]:
        async with self._turns:
            self._admissions.check(username)
            now = self._now_ms()
            if now > until or self._hourly.retry_at(username, now) is not None:
                raise NotNow
            self._hourly.record(username, now)
            yield

    # ---- the end ----

    def forget(self, username: str) -> None:
        self._hourly.forget(username)
        self._admissions.forget(username)

    async def close(self) -> None:
        """Let the questions under way end, if they do soon, and close the policy."""
        await self._admissions.close()
