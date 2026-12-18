"""Dictation polish: configuration, the prompt, the provider client and the two routes (A29)."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from rc_gateway.app import build_state, create_app
from rc_gateway.config import ConfigError, PolishConfig, load_config
from rc_gateway.polish import (
    MODELS_SHARE_SECONDS,
    PolishClient,
    PolishError,
)
from rc_gateway.polish_prompt import (
    ContextMessage,
    build_messages,
    clean_answer,
    drop_reasoning,
    system_text,
)

from .conftest import FIXTURE_DIR, FakePolisher, drain_until, make_config

MODELS_PATH = "/api/polish/models"
POLISH_PATH = "/api/polish"


def fixture(name: str) -> Any:
    return json.loads((FIXTURE_DIR / "http" / name).read_text(encoding="utf-8"))


def polish_config(**overrides: Any) -> PolishConfig:
    values: dict[str, Any] = {
        "base_url": "https://polish.example/v1",
        "api_key": "secret",
        "models": (),
        "timeout_seconds": 20.0,
    }
    values.update(overrides)
    return PolishConfig(**values)


def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **values: str) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://rc.example.com")
    monkeypatch.setenv("RC_PASSWORD", "hunter2hunter2")
    monkeypatch.delenv("WEB_PUSH_CONTACT", raising=False)
    for name in (
        "POLISH_BASE_URL",
        "POLISH_API_KEY",
        "POLISH_MODELS",
        "POLISH_TIMEOUT_SECONDS",
        "POLISH_MAX_OUTPUT_TOKENS",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


# --- E1 configuration ---------------------------------------------------------------------


def test_polish_needs_both_a_base_url_and_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env(monkeypatch, tmp_path)
    assert load_config(load_env_file=False).polish.enabled is False

    env(monkeypatch, tmp_path, POLISH_BASE_URL="https://polish.example/v1/")
    assert load_config(load_env_file=False).polish.enabled is False

    env(monkeypatch, tmp_path, POLISH_API_KEY="secret")
    assert load_config(load_env_file=False).polish.enabled is False

    env(
        monkeypatch,
        tmp_path,
        POLISH_BASE_URL="https://polish.example/v1/",
        POLISH_API_KEY="secret",
    )
    polish = load_config(load_env_file=False).polish
    assert polish.enabled is True
    # The trailing slash is dropped once, here, so every request path is built the same way.
    assert polish.base_url == "https://polish.example/v1"
    assert polish.models == ()
    assert polish.timeout_seconds == 20.0
    assert polish.max_output_tokens is None


def test_the_allowlist_and_the_timeout_are_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env(
        monkeypatch,
        tmp_path,
        POLISH_BASE_URL="https://polish.example/v1",
        POLISH_API_KEY="secret",
        POLISH_MODELS=" gpt-4.1-mini , gpt-4.1 ,, gpt-4.1 ",
        POLISH_TIMEOUT_SECONDS="35",
    )
    polish = load_config(load_env_file=False).polish
    assert polish.models == ("gpt-4.1-mini", "gpt-4.1")
    assert polish.timeout_seconds == 35.0

    env(monkeypatch, tmp_path, POLISH_TIMEOUT_SECONDS="soon")
    with pytest.raises(ConfigError) as invalid:
        load_config(load_env_file=False)
    assert "POLISH_TIMEOUT_SECONDS" in str(invalid.value)

    env(monkeypatch, tmp_path, POLISH_TIMEOUT_SECONDS="0")
    with pytest.raises(ConfigError):
        load_config(load_env_file=False)


def test_the_output_cap_is_optional_and_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env(monkeypatch, tmp_path, POLISH_MAX_OUTPUT_TOKENS="")
    assert load_config(load_env_file=False).polish.max_output_tokens is None

    env(monkeypatch, tmp_path, POLISH_MAX_OUTPUT_TOKENS="3000")
    assert load_config(load_env_file=False).polish.max_output_tokens == 3000

    for bad in ("lots", "2.5", "0", "-1"):
        env(monkeypatch, tmp_path, POLISH_MAX_OUTPUT_TOKENS=bad)
        with pytest.raises(ConfigError) as invalid:
            load_config(load_env_file=False)
        assert "POLISH_MAX_OUTPUT_TOKENS" in str(invalid.value)


# --- E2 the prompt ------------------------------------------------------------------------


def test_moderate_keeps_the_words_and_strong_may_restructure() -> None:
    moderate = system_text("moderate")
    strong = system_text("strong")
    for text in (moderate, strong):
        assert text.startswith("You are a text editor, not an assistant.")
        assert "<dictation>" in text and "<reference_only>" in text
        assert "Output only the edited text" in text
        assert "language the text was spoken in" in text
        assert text.endswith(
            "Output: Can you check why the build is failing on CI? Is it the lockfile?"
        )
        assert "登录接口为什么会报 500？" in text  # noqa: RUF001
    assert "Level: light." in moderate and "Level: strong." not in moderate
    assert "Level: strong." in strong and "Level: light." not in strong
    assert "If the speaker only asked a question" in strong
    assert "The speaker chose the language en." in system_text("strong", "en")
    assert "chose the language" not in system_text("strong", "auto")
    before, examples = system_text("moderate", "en").split("\n\nExamples", 1)
    assert before.endswith("\n\nThe speaker chose the language en.")
    assert examples.startswith(" (the output")


def test_the_prompt_is_one_system_and_one_user_message() -> None:
    request = fixture("polish.request.json")
    context = [ContextMessage(role=item["role"], text=item["text"]) for item in request["context"]]
    messages = build_messages(
        request["text"],
        strength=request["strength"],
        language=request["language"],
        context=context,
    )
    assert [item["role"] for item in messages] == ["system", "user"]
    first, second = request["context"][0]["text"], request["context"][1]["text"]
    assert messages[1]["content"] == (
        f"<reference_only>\n[developer] {first}\n[agent] {second}\n</reference_only>\n\n"
        f"<dictation>\n{request['text']}\n</dictation>"
    )


def test_no_context_omits_the_reference_block() -> None:
    messages = build_messages("hello", strength="moderate")
    assert messages[1]["content"] == "<dictation>\nhello\n</dictation>"


def test_the_prompt_trims_to_the_schema_limits() -> None:
    context = [ContextMessage(role="user", text=f"turn {index}") for index in range(30)]
    context.append(ContextMessage(role="assistant", text="x" * 5000))
    context.append(ContextMessage(role="assistant", text="   "))
    messages = build_messages("a" * 9000, strength="moderate", context=context)
    # The last twenty items are taken first, then the blank one is dropped: 19 lines remain.
    content = messages[1]["content"]
    reference, dictation = content.split("\n</reference_only>\n\n")
    lines = reference.removeprefix("<reference_only>\n").split("\n")
    assert len(lines) == 19
    assert lines[0] == "[developer] turn 12"
    assert lines[-1] == "[agent] " + "x" * 800
    assert dictation == f"<dictation>\n{'a' * 8192}\n</dictation>"


@pytest.mark.parametrize(
    ("raw", "answer"),
    [
        ("<think>The user wants it tidy.</think>\n\nStay solid green.", "\n\nStay solid green."),
        ("  <think>a</think>Rename </think> later.", "Rename </think> later."),
        ("planning the reply\n</think>\nfirst</think>Stay solid green.", "Stay solid green."),
        ("<think>The user wants", ""),
        ("Use the <think> tag here.", "Use the <think> tag here."),
        ("  Stay solid green.  ", "  Stay solid green.  "),
    ],
)
def test_reasoning_written_into_the_answer_is_dropped(raw: str, answer: str) -> None:
    assert drop_reasoning(raw) == answer


def test_an_answer_loses_one_surrounding_quote_pair() -> None:
    assert clean_answer('  "Stay solid green."  ') == "Stay solid green."
    assert clean_answer("“Stay solid green.”") == "Stay solid green."
    assert clean_answer('Rename "green" to "idle".') == 'Rename "green" to "idle".'
    assert clean_answer("") == ""


# --- E2 the provider client ---------------------------------------------------------------


def mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


#: JSON answers to ``/models`` that are no model index.
NO_INDEX_BODIES: list[Any] = [{"object": "list"}, {"data": None}, {"data": {"id": "x"}}, "x"]


def listing_of(*ids: str) -> httpx.Response:
    return httpx.Response(200, json={"data": [{"id": item} for item in ids]})


@pytest.mark.asyncio
async def test_the_models_list_is_fetched_again_after_a_short_window() -> None:
    calls: list[str] = []
    offered = ["gpt-4.1", "gpt-4.1-mini"]
    clock = [0.0]

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        assert request.headers.get("Authorization") == "Bearer secret"
        return listing_of(*offered)

    async with mock_client(handler) as http:
        client = PolishClient(polish_config(), http, clock=lambda: clock[0])
        first = await client.models()
        # A model added upstream inside the window waits for the next fetch.
        offered.append("gpt-5")
        clock[0] = MODELS_SHARE_SECONDS - 1
        shared = await client.models()
        clock[0] = MODELS_SHARE_SECONDS + 1
        fresh = await client.models()

    assert [item.id for item in first] == ["gpt-4.1", "gpt-4.1-mini"]
    assert [item.label for item in first] == ["gpt-4.1", "gpt-4.1-mini"]
    assert shared == first
    assert [item.id for item in fresh] == ["gpt-4.1", "gpt-4.1-mini", "gpt-5"]
    assert calls == ["https://polish.example/v1/models"] * 2


@pytest.mark.asyncio
async def test_concurrent_calls_share_one_fetch() -> None:
    calls: list[str] = []
    gate = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        await gate.wait()
        return listing_of("gpt-4.1")

    async def release() -> None:
        gate.set()

    async with mock_client(handler) as http:
        client = PolishClient(polish_config(), http)
        # The gate opens only after every caller has reached the fetch in flight.
        *answers, _ = await asyncio.gather(
            client.models(), client.models(), client.models(), release()
        )

    assert [[item.id for item in answer] for answer in answers] == [["gpt-4.1"]] * 3
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_a_failed_fetch_serves_the_last_list_that_loaded() -> None:
    calls: list[str] = []
    clock = [0.0]
    answers: list[httpx.Response | Exception] = [
        listing_of("gpt-4.1"),
        httpx.Response(500, json={"error": "boom"}),
        httpx.ConnectError("refused"),
        httpx.Response(200, content=b"<html>"),
        listing_of("gpt-4.1", "gpt-5"),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async with mock_client(handler) as http:
        client = PolishClient(polish_config(), http, clock=lambda: clock[0])
        served = []
        for step in range(5):
            clock[0] = step * (MODELS_SHARE_SECONDS + 1)
            served.append([item.id for item in await client.models()])

    # Each failure still fetched, served the last list, and left the next call to fetch again.
    assert served == [["gpt-4.1"]] * 4 + [["gpt-4.1", "gpt-5"]]
    assert len(calls) == 5


@pytest.mark.asyncio
async def test_a_failed_fetch_with_no_earlier_list_raises() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(503)

    async with mock_client(handler) as http:
        client = PolishClient(polish_config(), http)
        with pytest.raises(PolishError) as first:
            await client.models()
        # Nothing was kept from the failure: the next call fetches again and fails the same way.
        with pytest.raises(PolishError) as second:
            await client.models()
    assert first.value.code == second.value.code == "upstream"
    assert len(calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("body", NO_INDEX_BODIES)
async def test_a_body_that_is_no_model_index_is_a_failure_without_an_allowlist(body: Any) -> None:
    clock = [0.0]

    def no_index() -> httpx.Response:
        return httpx.Response(200, json=body)

    answers = [no_index(), listing_of("gpt-4.1"), no_index()]

    async with mock_client(lambda request: answers.pop(0)) as http:
        client = PolishClient(polish_config(), http, clock=lambda: clock[0])
        with pytest.raises(PolishError) as failed:
            await client.models()
        loaded = await client.models()
        clock[0] = MODELS_SHARE_SECONDS + 1
        served = await client.models()

    assert failed.value.code == "upstream"
    assert [item.id for item in loaded] == ["gpt-4.1"]
    assert served == loaded
    assert answers == []


@pytest.mark.asyncio
async def test_an_empty_model_index_is_an_empty_list() -> None:
    clock = [0.0]
    answers = [listing_of("gpt-4.1"), listing_of()]

    async with mock_client(lambda request: answers.pop(0)) as http:
        client = PolishClient(polish_config(), http, clock=lambda: clock[0])
        loaded = await client.models()
        clock[0] = MODELS_SHARE_SECONDS + 1
        emptied = await client.models()

    # Unlike a failure, a valid empty index replaces the last list.
    assert [item.id for item in loaded] == ["gpt-4.1"]
    assert emptied == []
    assert answers == []


@pytest.mark.asyncio
async def test_the_allowlist_filters_orders_and_stands_in_for_a_missing_index() -> None:
    def listing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "gpt-4.1-mini"}, {"id": "other"}]})

    config = polish_config(models=("gpt-4.1", "gpt-4.1-mini"))
    async with mock_client(listing) as http:
        filtered = await PolishClient(config, http).models()
    assert [item.id for item in filtered] == ["gpt-4.1-mini"]

    for status in (404, 405):

        def no_index(request: httpx.Request, code: int = status) -> httpx.Response:
            return httpx.Response(code)

        async with mock_client(no_index) as http:
            served = await PolishClient(config, http).models()
        assert [item.id for item in served] == ["gpt-4.1", "gpt-4.1-mini"]

    # So does a provider that answers with something other than a model index.
    for body in NO_INDEX_BODIES:

        def other_body(request: httpx.Request, answer: Any = body) -> httpx.Response:
            return httpx.Response(200, json=answer)

        async with mock_client(other_body) as http:
            served = await PolishClient(config, http).models()
        assert [item.id for item in served] == ["gpt-4.1", "gpt-4.1-mini"]

    async with mock_client(lambda request: httpx.Response(200, json={"data": []})) as http:
        empty = await PolishClient(config, http).models()
    assert [item.id for item in empty] == ["gpt-4.1", "gpt-4.1-mini"]

    # Without an allowlist there is nothing to stand in with, so the failure stays a failure.
    async with mock_client(lambda request: httpx.Response(404)) as http:
        with pytest.raises(PolishError) as missing:
            await PolishClient(polish_config(), http).models()
    assert missing.value.code == "upstream"


@pytest.mark.asyncio
async def test_a_completion_carries_the_prompt_and_returns_the_text() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": '  "Stay solid green."  '}}]}
        )

    async with mock_client(handler) as http:
        polished = await PolishClient(polish_config(), http).polish(
            "um the green blinking thing",
            model="gpt-4.1-mini",
            strength="strong",
            language="en",
            context=[ContextMessage(role="user", text="Make the dot pulse.")],
        )

    assert polished == "Stay solid green."
    assert seen["url"] == "https://polish.example/v1/chat/completions"
    body = seen["body"]
    assert body["model"] == "gpt-4.1-mini"
    assert body["temperature"] == 0.2
    assert body["stream"] is False
    # No cap is configured, so none is sent: a thinking model keeps room to answer.
    assert "max_tokens" not in body
    assert [item["role"] for item in body["messages"]] == ["system", "user"]
    assert body["messages"][1]["content"].startswith("<reference_only>\n[developer] Make the dot")
    assert body["messages"][1]["content"].endswith(
        "<dictation>\num the green blinking thing\n</dictation>"
    )


@pytest.mark.asyncio
async def test_an_empty_answer_a_bad_status_and_a_timeout_are_upstream_failures() -> None:
    async with mock_client(
        lambda request: httpx.Response(200, json={"choices": [{"message": {"content": "  "}}]})
    ) as http:
        with pytest.raises(PolishError) as empty:
            await _polish(PolishClient(polish_config(), http))
    assert empty.value.code == "upstream"

    async with mock_client(lambda request: httpx.Response(500, json={"error": "boom"})) as http:
        with pytest.raises(PolishError):
            await _polish(PolishClient(polish_config(), http))

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    async with mock_client(timeout) as http:
        with pytest.raises(PolishError) as timed_out:
            await _polish(PolishClient(polish_config(), http))
    assert timed_out.value.code == "upstream"

    async with mock_client(timeout) as http:
        with pytest.raises(PolishError):
            await PolishClient(polish_config(), http).models()


@pytest.mark.asyncio
async def test_the_configured_output_cap_is_sent() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "Done."}}]})

    async with mock_client(handler) as http:
        assert await _polish(PolishClient(polish_config(max_output_tokens=1200), http)) == "Done."
    assert seen[0]["max_tokens"] == 1200


@pytest.mark.asyncio
async def test_reasoning_in_the_answer_is_dropped_before_the_draft() -> None:
    content = '<think>Tidy the request.</think>\n\n"Stay solid green."'
    answer = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
    async with mock_client(lambda request: httpx.Response(200, json=answer)) as http:
        assert await _polish(PolishClient(polish_config(), http)) == "Stay solid green."


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "finish", "reason"),
    [
        ("", "length", "the model reached its output limit before answering"),
        ("<think>The user wants", "length", "the model reached its output limit before answering"),
        ("", "content_filter", "the provider's content filter withheld the answer"),
        ("<think>The user wants</think>  ", "stop", "the answer held only the model's reasoning"),
        ("  ", "stop", "the model returned no text"),
        (None, None, "the model returned no text"),
    ],
)
async def test_an_empty_answer_is_logged_with_its_reason(
    caplog: pytest.LogCaptureFixture, content: str | None, finish: str | None, reason: str
) -> None:
    choice: dict[str, Any] = {"message": {"content": content}}
    if finish is not None:
        choice["finish_reason"] = finish
    caplog.set_level(logging.WARNING, logger="rc_gateway.polish")
    async with mock_client(lambda request: httpx.Response(200, json={"choices": [choice]})) as http:
        with pytest.raises(PolishError) as empty:
            await _polish(PolishClient(polish_config(), http))
    assert empty.value.code == "upstream"
    [record] = [item for item in caplog.records if item.name == "rc_gateway.polish"]
    assert record.getMessage() == "polish provider returned an empty answer"
    # The reason and the finish reason only: nothing the model wrote reaches the log.
    assert getattr(record, "fields", None) == {"reason": reason, "finish_reason": finish}


async def _polish(client: PolishClient) -> str:
    return await client.polish(
        "um the green thing", model="m", strength="moderate", language=None, context=()
    )


# --- E3 the routes ------------------------------------------------------------------------


def test_the_client_exists_only_when_the_operator_configured_one(tmp_path: Path) -> None:
    configured = build_state(make_config(tmp_path, polish=polish_config()))
    assert isinstance(configured.polisher, PolishClient)
    off = build_state(
        make_config(
            tmp_path, polish=PolishConfig(base_url="", api_key="", models=(), timeout_seconds=20.0)
        )
    )
    assert off.polisher is None


def test_the_routes_answer_unsupported_without_a_configured_model(tmp_path: Path) -> None:
    config = make_config(
        tmp_path, polish=PolishConfig(base_url="", api_key="", models=(), timeout_seconds=20.0)
    )
    with TestClient(create_app(build_state(config))) as offline:
        token = offline.post(
            "/api/login",
            json={"username": "admin", "password": config.password},
            headers={"Origin": config.public_origin},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert offline.get("/api/config", headers=headers).json()["polish"]["enabled"] is False
        listed = offline.get(MODELS_PATH, headers=headers)
        assert listed.status_code == 503
        assert listed.json()["error"]["code"] == "unsupported"
        refused = offline.post(
            POLISH_PATH,
            json={"text": "hi", "model": "m", "strength": "moderate", "context": []},
            headers=headers,
        )
        assert refused.status_code == 503
        assert refused.json()["error"]["code"] == "unsupported"


def test_both_routes_need_a_signed_in_user(client: TestClient, polisher: FakePolisher) -> None:
    assert client.get(MODELS_PATH).status_code == 401
    assert (
        client.post(
            POLISH_PATH, json={"text": "hi", "model": "m", "strength": "moderate", "context": []}
        ).status_code
        == 401
    )
    assert polisher.calls == []


def test_the_models_route_serves_what_the_provider_offers(
    client: TestClient, auth: dict[str, str], polisher: FakePolisher
) -> None:
    from rc_gateway.polish import PolishModel

    polisher.models_offered = [
        PolishModel(id="gpt-4.1-mini", label="gpt-4.1-mini"),
        PolishModel(id="gpt-4.1", label="gpt-4.1"),
    ]
    response = client.get(MODELS_PATH, headers=auth)
    assert response.status_code == 200
    assert response.json() == fixture("polish.models.response.json")

    polisher.models_fail = "provider down"
    failed = client.get(MODELS_PATH, headers=auth)
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "upstream"


def test_the_request_fixture_is_polished_into_the_response_fixture(
    client: TestClient, auth: dict[str, str], polisher: FakePolisher
) -> None:
    request = fixture("polish.request.json")
    expected = fixture("polish.response.json")
    polisher.text = expected["text"]
    response = client.post(POLISH_PATH, json=request, headers=auth)
    assert response.status_code == 200
    assert response.json() == expected

    call = polisher.calls[0]
    assert call["text"] == request["text"]
    assert call["model"] == request["model"]
    assert call["strength"] == request["strength"]
    assert call["language"] == request["language"]
    assert [item.role for item in call["context"]] == ["user", "assistant"]


def test_a_provider_failure_is_a_bad_gateway(
    client: TestClient, auth: dict[str, str], polisher: FakePolisher
) -> None:
    polisher.fail = "provider down"
    response = client.post(
        POLISH_PATH,
        json={"text": "hi there", "model": "m", "strength": "moderate", "context": []},
        headers=auth,
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "upstream"


@pytest.mark.parametrize(
    "body",
    [
        {"model": "m", "strength": "moderate", "context": []},
        {"text": "", "model": "m", "strength": "moderate", "context": []},
        {"text": "   ", "model": "m", "strength": "moderate", "context": []},
        {"text": "x" * 8193, "model": "m", "strength": "moderate", "context": []},
        {"text": "hi", "model": "", "strength": "moderate", "context": []},
        {"text": "hi", "model": "m", "strength": "gentle", "context": []},
        {"text": "hi", "model": "m", "context": []},
        {"text": "hi", "model": "m", "strength": "moderate"},
        {"text": "hi", "model": "m", "strength": "moderate", "context": {}},
        {
            "text": "hi",
            "model": "m",
            "strength": "moderate",
            "context": [{"role": "user", "text": "t"}] * 21,
        },
        {
            "text": "hi",
            "model": "m",
            "strength": "moderate",
            "context": [{"role": "user", "text": "x" * 4001}],
        },
        {
            "text": "hi",
            "model": "m",
            "strength": "moderate",
            "context": [{"role": "system", "text": "t"}],
        },
        {"text": "hi", "model": "m", "strength": "moderate", "context": [], "language": "e" * 33},
    ],
)
def test_a_malformed_request_is_refused_without_calling_the_provider(
    client: TestClient, auth: dict[str, str], polisher: FakePolisher, body: dict[str, Any]
) -> None:
    response = client.post(POLISH_PATH, json=body, headers=auth)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"
    assert polisher.calls == []


def test_a_model_outside_the_allowlist_is_refused(tmp_path: Path, polisher: FakePolisher) -> None:
    config = make_config(
        tmp_path,
        polish=PolishConfig(
            base_url="https://polish.example/v1",
            api_key="k",
            models=("gpt-4.1-mini",),
            timeout_seconds=20.0,
        ),
    )
    with TestClient(create_app(build_state(config, polisher=polisher))) as app:
        token = app.post(
            "/api/login",
            json={"username": "admin", "password": config.password},
            headers={"Origin": config.public_origin},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        body = {"text": "hi there", "model": "other", "strength": "moderate", "context": []}
        assert app.post(POLISH_PATH, json=body, headers=headers).status_code == 400
        body["model"] = "gpt-4.1-mini"
        assert app.post(POLISH_PATH, json=body, headers=headers).status_code == 200
    assert [call["model"] for call in polisher.calls] == ["gpt-4.1-mini"]


def test_a_burst_of_requests_is_rate_limited(
    client: TestClient, auth: dict[str, str], state: Any
) -> None:
    from rc_gateway.app import POLISH_MAX_PER_IP

    state.polish_limiter.reset()
    for _ in range(POLISH_MAX_PER_IP):
        assert client.get(MODELS_PATH, headers=auth).status_code == 200
    limited = client.get(MODELS_PATH, headers=auth)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "too_many_requests"
    state.polish_limiter.reset()


# --- E3 what hello and config report ------------------------------------------------------


def test_hello_and_config_report_polish(client: TestClient, auth: dict[str, str]) -> None:
    assert client.get("/api/config", headers=auth).json()["polish"] == {"enabled": True}
    with client.websocket_connect("/ws/app", headers=auth) as app:
        hello = drain_until(app, "hello")
    assert hello["polish"] == {"enabled": True}
