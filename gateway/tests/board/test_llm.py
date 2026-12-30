"""A62: the board's one model call, an OpenAI-compatible chat completion."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from rc_gateway.board.limits import MAX_OUTPUT_TOKENS, MODEL_TIMEOUT_SECONDS, TEMPERATURE
from rc_gateway.board.llm import ChatModel, Completion, ModelFailure

MESSAGES = [{"role": "system", "content": "rules"}, {"role": "user", "content": "board"}]


def model(handler: Any) -> tuple[ChatModel, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        result: httpx.Response = handler(request)
        return result

    client = httpx.AsyncClient(transport=httpx.MockTransport(record))
    return ChatModel("https://models.invalid/v1/", "sk-board", "board-model", client), seen


def completion(
    content: str, usage: dict[str, Any] | None = None, *, finish_reason: str | None = None
) -> httpx.Response:
    choice: dict[str, Any] = {"message": {"role": "assistant", "content": content}}
    if finish_reason is not None:
        choice["finish_reason"] = finish_reason
    body: dict[str, Any] = {"choices": [choice]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


async def test_the_request_is_two_messages_without_streaming() -> None:
    chat, seen = model(lambda request: completion('{"items": []}'))
    answer = await chat.complete(MESSAGES)
    assert answer == Completion('{"items": []}')
    (request,) = seen
    assert request.url == "https://models.invalid/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer sk-board"
    assert json.loads(request.content) == {
        "model": "board-model",
        "messages": MESSAGES,
        "temperature": TEMPERATURE,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "stream": False,
    }
    assert (TEMPERATURE, MAX_OUTPUT_TOKENS) == (0.1, 1500)
    assert request.extensions["timeout"]["read"] == MODEL_TIMEOUT_SECONDS == 45


async def test_another_feature_asks_under_its_own_name_and_time_and_without_a_ceiling(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The project summaries (A74) use the same client; the board's numbers and words stay."""
    answers = [completion("{}"), httpx.Response(503)]
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: answers.pop(0)))
    chat = ChatModel(
        "https://models.invalid/v1",
        "sk",
        "summary-model",
        client,
        feature="summary",
        timeout=90,
        max_output_tokens=None,
    )
    assert chat.body(MESSAGES) == {
        "model": "summary-model",
        "messages": MESSAGES,
        "temperature": TEMPERATURE,
        "stream": False,
    }
    assert await chat.complete(MESSAGES) == Completion("{}")
    with pytest.raises(ModelFailure, match="the summary model answered 503"):
        await chat.complete(MESSAGES)
    [line] = [record for record in caplog.records if record.name == "rc_gateway.board.llm"]
    assert line.getMessage() == "summary model refused the request"


async def test_usage_is_read_when_the_provider_reports_it() -> None:
    usage = {"prompt_tokens": 3100, "completion_tokens": 240, "total_tokens": 3340}
    chat, _ = model(lambda request: completion("{}", usage))
    assert await chat.complete(MESSAGES) == Completion("{}", 3100, 240)


@pytest.mark.parametrize(
    ("finish_reason", "cut_off"),
    [("length", True), ("stop", False), ("content_filter", False), (None, False)],
)
async def test_an_answer_ended_at_its_length_is_marked(
    finish_reason: str | None, cut_off: bool
) -> None:
    chat, _ = model(lambda request: completion('{"items": [', finish_reason=finish_reason))
    assert (await chat.complete(MESSAGES)).cut_off is cut_off
    # One of a model that was still thinking says nothing at all.
    chat, _ = model(lambda request: completion("<think>Well", finish_reason=finish_reason))
    with pytest.raises(ModelFailure, match="empty answer") as failure:
        await chat.complete(MESSAGES)
    assert (failure.value.answered, failure.value.cut_off) == (True, cut_off)


@pytest.mark.parametrize(
    ("response", "answered"),
    [
        (completion(""), True),
        (httpx.Response(200, json={"choices": [{}]}), True),
        # An error sent as a success.
        (httpx.Response(200, json={"error": {"message": "overloaded"}}), False),
        (httpx.Response(200, json={"choices": []}), False),
        (httpx.Response(200, text="<html>"), False),
        (httpx.Response(429), False),
        (httpx.Response(502), False),
        (httpx.ReadTimeout("slow"), False),
    ],
    ids=["empty", "no message", "error", "no choices", "not json", "429", "502", "time-out"],
)
async def test_a_failure_says_whether_the_provider_gave_a_completion(
    response: httpx.Response | httpx.ReadTimeout, answered: bool
) -> None:
    def give(request: httpx.Request) -> httpx.Response:
        if isinstance(response, httpx.ReadTimeout):
            raise response
        return response

    chat, _ = model(give)
    with pytest.raises(ModelFailure) as failure:
        await chat.complete(MESSAGES)
    assert failure.value.answered is answered


async def test_reasoning_written_into_the_answer_is_dropped_before_parsing() -> None:
    chat, _ = model(lambda request: completion('<think>Two items.</think>\n{"items": []}'))
    assert await chat.complete(MESSAGES) == Completion('\n{"items": []}')
    chat, _ = model(lambda request: completion('reasoning</think>{"items": []}'))
    assert await chat.complete(MESSAGES) == Completion('{"items": []}')


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, json={"error": {"message": "boom"}}),
        httpx.Response(404, json={}),
        httpx.Response(200, text="not json"),
        completion(""),
        completion("   "),
        completion('<think>{"items": ['),
        httpx.Response(200, json={"choices": []}),
    ],
)
async def test_a_failed_or_empty_answer_is_a_model_failure(response: httpx.Response) -> None:
    chat, _ = model(lambda request: response)
    with pytest.raises(ModelFailure):
        await chat.complete(MESSAGES)


async def test_a_timeout_or_an_unreachable_provider_is_a_model_failure() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    def gone(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    for handler in (slow, gone):
        chat, _ = model(handler)
        with pytest.raises(ModelFailure):
            await chat.complete(MESSAGES)


async def test_a_model_closes_only_the_client_it_made() -> None:
    shared = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: completion("{}")))
    await ChatModel("https://models.invalid", "", "m", shared).close()
    assert not shared.is_closed
    own = ChatModel("https://models.invalid", "", "m")
    own._http()
    await own.close()
    assert own._client is None
    await shared.aclose()
