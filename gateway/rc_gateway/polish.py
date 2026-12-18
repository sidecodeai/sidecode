"""Dictation polish through the operator's OpenAI-compatible model (A29).

This is the one place the gateway talks to a language model, and it does so only on an app's
request: it lists the provider's models and sends one dictation, with the conversation the app
already shows, through ``/chat/completions``. The text and the conversation live in memory for the
length of that call. They are never logged, never stored and never forwarded to a device — the
answer goes back to the app that asked, as a draft in its composer.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from .config import PolishConfig
from .logging import logger
from .polish_prompt import ContextMessage, build_messages, clean_answer, drop_reasoning

log = logger("rc_gateway.polish")

#: Calls for the model list this soon after a fetch loaded it share that fetch, so several
#: Settings screens opening together make one provider request; any later call fetches again.
MODELS_SHARE_SECONDS = 5.0
TEMPERATURE = 0.2
#: Statuses that mean "this provider has no model index", as opposed to a provider in trouble.
_NO_MODELS_STATUSES = (404, 405)


class PolishError(RuntimeError):
    def __init__(self, message: str, code: str = "upstream") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PolishModel:
    id: str
    label: str


class Polisher(Protocol):
    async def models(self) -> list[PolishModel]: ...

    async def polish(
        self,
        text: str,
        *,
        model: str,
        strength: str,
        language: str | None,
        context: Sequence[ContextMessage],
    ) -> str: ...


class PolishClient:
    """An OpenAI-compatible provider: ``GET /models`` and ``POST /chat/completions``."""

    def __init__(
        self,
        config: PolishConfig,
        client: httpx.AsyncClient | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self._client = client
        self._owns_client = client is None
        self._clock = clock
        self._listed: list[PolishModel] | None = None
        self._listed_at = 0.0
        self._listing: asyncio.Task[list[PolishModel]] | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.config.timeout_seconds, trust_env=False)
        return self._client

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.config.api_key}"} if self.config.api_key else {}

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    async def models(self) -> list[PolishModel]:
        """The models an app may choose from, fetched from the provider for each call.

        A call within ``MODELS_SHARE_SECONDS`` of the last load, or while a fetch is in flight,
        shares that fetch instead of starting its own.
        """
        if self._listed is not None and self._clock() - self._listed_at < MODELS_SHARE_SECONDS:
            return list(self._listed)
        if self._listing is None:
            self._listing = asyncio.create_task(self._load_models())
        # Shielded, so a caller that goes away does not cancel the fetch the others are awaiting.
        return list(await asyncio.shield(self._listing))

    async def polish(
        self,
        text: str,
        *,
        model: str,
        strength: str,
        language: str | None,
        context: Sequence[ContextMessage],
    ) -> str:
        """Send one dictation through the model and return the polished text.

        The answer is capped only by ``max_output_tokens`` in the configuration, when it is set.
        """
        body: dict[str, Any] = {
            "model": model,
            "messages": build_messages(text, strength=strength, language=language, context=context),
            "temperature": TEMPERATURE,
            "stream": False,
        }
        if self.config.max_output_tokens is not None:
            body["max_tokens"] = self.config.max_output_tokens
        try:
            response = await self._http().post(
                f"{self.config.base_url}/chat/completions",
                json=body,
                headers=self._headers(),
                timeout=self.config.timeout_seconds,
            )
        except httpx.HTTPError as exc:
            raise _unreachable(exc) from exc
        payload = _decoded(response)
        content = _completion_text(payload)
        answer = clean_answer(drop_reasoning(content))
        if not answer:
            # Why, as far as the response tells it; never the text itself.
            finish = _finish_reason(payload)
            log.warning(
                "polish provider returned an empty answer",
                reason=_empty_reason(finish, content),
                finish_reason=finish,
            )
            raise PolishError("the polish provider returned an empty answer")
        return answer

    async def _load_models(self) -> list[PolishModel]:
        """Fetch the list; a failed fetch serves the last list that loaded, if there is one."""
        try:
            found = self._allowed(await self._fetch_model_ids())
        except PolishError:
            if self._listed is None:
                raise
            return self._listed
        finally:
            self._listing = None
        self._listed = found
        self._listed_at = self._clock()
        return found

    async def _fetch_model_ids(self) -> list[str]:
        """The provider's model index, or the operator's allowlist when it has none."""
        try:
            response = await self._http().get(
                f"{self.config.base_url}/models",
                headers=self._headers(),
                timeout=self.config.timeout_seconds,
            )
        except httpx.HTTPError as exc:
            raise _unreachable(exc) from exc
        if response.status_code in _NO_MODELS_STATUSES and self.config.models:
            # A provider with no model index is usable as long as the operator named the models.
            return list(self.config.models)
        ids = _model_ids(_decoded(response))
        if ids is not None:
            return ids
        if self.config.models:
            # So is one that answers with something other than a model index.
            return list(self.config.models)
        log.warning("polish provider returned no model index")
        raise PolishError("the polish provider returned no model index")

    def _allowed(self, ids: Sequence[str]) -> list[PolishModel]:
        """Filter and order by ``POLISH_MODELS``; an empty result falls back to the allowlist."""
        if not self.config.models:
            return [PolishModel(id=item, label=item) for item in ids]
        offered = set(ids)
        kept = [item for item in self.config.models if item in offered]
        return [PolishModel(id=item, label=item) for item in kept or self.config.models]


def _unreachable(exc: httpx.HTTPError) -> PolishError:
    log.warning("polish provider unreachable", error=type(exc).__name__)
    return PolishError("the polish provider is unreachable")


def _decoded(response: httpx.Response) -> Any:
    """Return the decoded body, or raise the ``PolishError`` the caller should surface."""
    if response.status_code >= 400:
        log.warning("polish provider rejected the request", status=response.status_code)
        raise PolishError(f"the polish provider returned {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise PolishError("the polish provider returned a non-JSON body") from exc


def _model_ids(payload: Any) -> list[str] | None:
    """Read ``data[].id`` out of an OpenAI-compatible model index; ``None`` for any other body."""
    data = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        return None
    ids: list[str] = []
    for item in data:
        identifier = item.get("id") if isinstance(item, dict) else None
        if isinstance(identifier, str) and identifier and identifier not in ids:
            ids.append(identifier)
    return ids


def _first_choice(payload: Any) -> dict[str, Any]:
    choices = payload.get("choices") if isinstance(payload, dict) else None
    first = choices[0] if isinstance(choices, list) and choices else None
    return first if isinstance(first, dict) else {}


def _completion_text(payload: Any) -> str:
    """Read ``choices[0].message.content`` out of a chat completion."""
    message = _first_choice(payload).get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, str) else ""


def _finish_reason(payload: Any) -> str | None:
    """Read ``choices[0].finish_reason``, when the provider reported one."""
    reason = _first_choice(payload).get("finish_reason")
    return reason if isinstance(reason, str) else None


def _empty_reason(finish_reason: str | None, content: str) -> str:
    """Why an answer came back empty, in the operator's words."""
    if finish_reason == "length":
        return "the model reached its output limit before answering"
    if finish_reason == "content_filter":
        return "the provider's content filter withheld the answer"
    if drop_reasoning(content) != content:
        return "the answer held only the model's reasoning"
    return "the model returned no text"
