"""The one model call of a board update: an OpenAI-compatible `/chat/completions` (A62).

Two messages, no streaming, a low temperature and a fixed ceiling on the answer. What comes back
is text for `prompt.parse`; the call itself only says whether there was an answer. Neither the
messages nor the answer are ever logged. The project summaries (A74) and the suggested replies (A83)
ask their models with the same client, each under its own name, timeout and ceiling, the summaries
without one.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from ..logging import logger
from ..polish_prompt import drop_reasoning
from .limits import MAX_OUTPUT_TOKENS, MODEL_TIMEOUT_SECONDS, TEMPERATURE

log = logger("rc_gateway.board.llm")

Message = Mapping[str, str]

#: The `finish_reason` of an answer that ended at a length limit, the model's or the request's.
ENDED_AT_LENGTH = "length"


class ModelFailure(RuntimeError):
    """The model could not be asked, or gave no usable answer: the update failed, not the board.

    ``answered`` says that the provider gave a completion with nothing to read in it, which is
    billed like any other; ``cut_off``, that such a one ended at its length. An error that was sent
    as a success is no completion.
    """

    def __init__(self, message: str, *, answered: bool = False, cut_off: bool = False) -> None:
        super().__init__(message)
        self.answered = answered
        self.cut_off = cut_off


@dataclass(frozen=True)
class Completion:
    text: str
    #: What the provider reported in `usage`, when it reported it.
    input_tokens: int | None = None
    output_tokens: int | None = None
    #: The answer ended at its length, so it may be half of one.
    cut_off: bool = False


class BoardModel(Protocol):
    async def complete(self, messages: Sequence[Message]) -> Completion: ...


async def complete_within(
    seconds: float, model: BoardModel, messages: Sequence[Message], *, feature: str
) -> Completion:
    """One call, over in ``seconds`` whatever comes back meanwhile.

    The client's own timeout counts from one byte to the next, and a provider may send blank lines
    for as long as it has no answer.
    """
    try:
        async with asyncio.timeout(seconds):
            return await model.complete(messages)
    except TimeoutError as exc:
        log.warning(f"{feature} model took too long", seconds=seconds)
        raise ModelFailure(f"the {feature} model took too long") from exc


class ChatModel:
    """One endpoint, one key and one model, asked once per update.

    ``feature`` is whose model it is, in the log and in a failure's words. With no
    ``max_output_tokens`` the request sets no ceiling: a model that thinks spends its tokens before
    it answers.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        client: httpx.AsyncClient | None = None,
        *,
        feature: str = "board",
        timeout: float = MODEL_TIMEOUT_SECONDS,
        max_output_tokens: int | None = MAX_OUTPUT_TOKENS,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.feature = feature
        self.timeout = timeout
        self.max_output_tokens = max_output_tokens
        self._client = client
        self._owns_client = client is None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout, trust_env=False)
        return self._client

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    def body(self, messages: Sequence[Message]) -> dict[str, Any]:
        ceiling = {} if self.max_output_tokens is None else {"max_tokens": self.max_output_tokens}
        return {
            "model": self.model,
            "messages": [dict(message) for message in messages],
            "temperature": TEMPERATURE,
            **ceiling,
            "stream": False,
        }

    async def complete(self, messages: Sequence[Message]) -> Completion:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            response = await self._http().post(
                f"{self.base_url}/chat/completions",
                json=self.body(messages),
                headers=headers,
                timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            log.warning(f"{self.feature} model unreachable", error=type(exc).__name__)
            raise ModelFailure(f"the {self.feature} model is unreachable") from exc
        if response.status_code >= 400:
            log.warning(f"{self.feature} model refused the request", status=response.status_code)
            raise ModelFailure(f"the {self.feature} model answered {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ModelFailure(
                f"the {self.feature} model answered with something other than JSON"
            ) from exc
        choice = _choice(payload)
        if choice is None:
            raise ModelFailure(f"the {self.feature} model answered without a completion")
        cut_off = choice.get("finish_reason") == ENDED_AT_LENGTH
        # Reasoning a model wrote into its answer is not part of the JSON that is parsed.
        text = drop_reasoning(_content(choice))
        if not text.strip():
            raise ModelFailure(
                f"the {self.feature} model returned an empty answer", answered=True, cut_off=cut_off
            )
        prompt_tokens, completion_tokens = _usage(payload)
        return Completion(text, prompt_tokens, completion_tokens, cut_off)


def _choice(payload: Any) -> dict[str, Any] | None:
    """``choices[0]`` of a chat completion, or ``None`` when the payload is not one."""
    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not isinstance(choices, list) or not choices:
        return None
    return choices[0] if isinstance(choices[0], dict) else {}


def _content(choice: dict[str, Any]) -> str:
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, str) else ""


def _usage(payload: Any) -> tuple[int | None, int | None]:
    usage = payload.get("usage") if isinstance(payload, dict) else None
    if not isinstance(usage, dict):
        return None, None
    return _count(usage.get("prompt_tokens")), _count(usage.get("completion_tokens"))


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None
