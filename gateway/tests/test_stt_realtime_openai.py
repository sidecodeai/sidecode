"""The ``realtime`` speech backend in OpenAI's own transcription session."""

from __future__ import annotations

import asyncio
import base64
import json
from array import array
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from websockets.asyncio.server import ServerConnection

from rc_gateway.app import build_state, create_app
from rc_gateway.config import SttConfig, is_transcription_intent, load_config
from rc_gateway.stt import SttError
from rc_gateway.stt_realtime import (
    AlibabaDialect,
    LiveTranscription,
    RealtimeTranscriber,
    dialect_for,
)
from rc_gateway.stt_realtime_openai import (
    COMMITTED_EVENT,
    COMPLETED_EVENT,
    DELTA_EVENT,
    FAILED_EVENT,
    OpenAIDialect,
    upsample_to_24k,
)

from .conftest import FakePolisher, FakeWebPushSender, drain_until, make_config
from .test_stt_realtime import SILENCE, FakeRealtimeServer

OPENAI_URL = "wss://api.openai.com/v1/realtime?intent=transcription"
MODEL = "gpt-live-transcribe"
RATE_REFUSAL = "Invalid 'session.audio.input.format.rate': integer below minimum value."


class FakeTranscriptionServer(FakeRealtimeServer):
    """A vendor that speaks OpenAI's GA transcription session the way OpenAI answers it.

    Every append is answered with a one-word delta under the item the next commit names; a commit
    answers ``committed`` and then that item's ``completed`` (the words, with a full stop), or
    ``failed`` with ``fail_on_commit``, and a commit on an empty buffer is an ``error``. With
    ``fail_on_append`` every append is answered with ``failed`` instead of a word, and with
    ``refuse_update`` the ``session.update`` is answered with the error OpenAI gives 16 kHz audio.
    """

    def __init__(
        self,
        *,
        fail_on_append: bool = False,
        fail_on_commit: bool = False,
        refuse_update: bool = False,
    ) -> None:
        super().__init__()
        self.fail_on_append = fail_on_append
        self.fail_on_commit = fail_on_commit
        self.refuse_update = refuse_update
        self.audio_sizes: list[int] = []

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}/v1/realtime?intent=transcription"

    async def _handle(self, connection: ServerConnection) -> None:
        request = connection.request
        assert request is not None
        self.headers = {key.lower(): value for key, value in request.headers.items()}
        self.path = request.path
        items = 1
        words: list[str] = []
        pending = 0
        await connection.send(json.dumps({"type": "session.created"}))
        async for raw in connection:
            event = json.loads(raw)
            self.requests.append(event)
            item = f"item_{items}"
            kind = event["type"]
            if kind == "session.update":
                if self.refuse_update:
                    await connection.send(_error(RATE_REFUSAL))
                    continue
                await connection.send(json.dumps({"type": "session.updated"}))
            elif kind == "input_audio_buffer.append":
                size = len(base64.b64decode(event["audio"]))
                self.audio_sizes.append(size)
                pending += size
                if self.fail_on_append:
                    await connection.send(_failed(item))
                    continue
                words.append(f"w{len(words) + 1}")
                await connection.send(_delta(item, f" {words[-1]}"))
            elif kind == "input_audio_buffer.commit":
                if pending == 0:
                    await connection.send(_error("buffer too small"))
                    continue
                pending = 0
                await connection.send(json.dumps({"type": COMMITTED_EVENT, "item_id": item}))
                if self.fail_on_commit:
                    await connection.send(_failed(item))
                else:
                    await connection.send(_completed(item, " ".join(words) + "."))
                items += 1
                words = []


def _delta(item: str, delta: str) -> str:
    return json.dumps({"type": DELTA_EVENT, "item_id": item, "content_index": 0, "delta": delta})


def _completed(item: str, transcript: str) -> str:
    return json.dumps({"type": COMPLETED_EVENT, "item_id": item, "transcript": transcript})


def _failed(item: str) -> str:
    return json.dumps(
        {"type": FAILED_EVENT, "item_id": item, "error": {"message": "audio unreadable"}}
    )


def _error(message: str) -> str:
    return json.dumps({"type": "error", "error": {"message": message}})


@pytest.fixture
def vendor() -> Iterator[FakeTranscriptionServer]:
    server = FakeTranscriptionServer()
    server.start()
    yield server
    server.stop()


def transcription_config(url: str) -> SttConfig:
    return SttConfig(
        provider="realtime", base_url="", api_key="sk-live", model=MODEL, realtime_url=url
    )


async def ignore(_: str) -> None:
    return None


def pcm(*samples: int) -> bytes:
    return array("h", samples).tobytes()


def samples(data: bytes) -> list[int]:
    return list(array("h", data))


# ------------------------------------------------------------------- the session


async def test_a_session_streams_deltas_and_ends_on_the_committed_items_transcript(
    vendor: FakeTranscriptionServer,
) -> None:
    partials: list[str] = []

    async def on_partial(text: str) -> None:
        partials.append(text)

    session = RealtimeTranscriber(transcription_config(vendor.url)).live(on_partial)
    await session.open()
    try:
        await session.append(SILENCE)
        await session.append(SILENCE)
        text = await session.finish()
    finally:
        await session.close()

    assert text == "w1 w2."
    assert partials[:2] == ["w1", "w1 w2"]
    assert partials[-1] == text
    assert session.language == "auto"
    assert vendor.headers["authorization"] == "Bearer sk-live"
    # The GA endpoint closes a socket that sends the beta header.
    assert "openai-beta" not in vendor.headers
    assert vendor.path == "/v1/realtime?intent=transcription"
    assert vendor.requests[0] == {
        "type": "session.update",
        "session": {
            "type": "transcription",
            "audio": {
                "input": {
                    "format": {"type": "audio/pcm", "rate": 24000},
                    "transcription": {"model": MODEL},
                    "turn_detection": None,
                }
            },
        },
    }
    # One commit on Done and nothing after it: the session has no `session.finish`.
    assert [event["type"] for event in vendor.requests[1:]] == [
        "input_audio_buffer.append",
        "input_audio_buffer.append",
        "input_audio_buffer.commit",
    ]
    # The apps' 16 kHz frames reach the vendor at 24 kHz.
    assert vendor.audio_sizes == [len(SILENCE) * 3 // 2] * 2


async def test_finishing_without_audio_since_the_last_commit_sends_nothing(
    vendor: FakeTranscriptionServer,
) -> None:
    session = LiveTranscription(vendor.url, "sk", ignore, model=MODEL)
    await session.open()
    try:
        for _ in range(50):
            if vendor.requests:
                break
            await asyncio.sleep(0.02)
        assert await session.finish() == ""
    finally:
        await session.close()
    assert [event["type"] for event in vendor.requests] == ["session.update"]


async def test_a_failed_item_while_dictating_fails_the_utterance() -> None:
    server = FakeTranscriptionServer(fail_on_append=True)
    server.start()
    errors: list[str] = []

    async def on_error(error: SttError) -> None:
        errors.append(str(error))

    session = LiveTranscription(server.url, "sk", ignore, on_error, model=MODEL)
    try:
        await session.open()
        await session.append(SILENCE)
        with pytest.raises(SttError, match="audio unreadable"):
            for _ in range(50):
                await asyncio.sleep(0.02)
                await session.append(SILENCE)
    finally:
        await session.close()
        server.stop()
    assert len(errors) == 1


async def test_a_failed_item_while_finishing_keeps_the_words_heard() -> None:
    server = FakeTranscriptionServer(fail_on_commit=True)
    server.start()
    errors: list[str] = []

    async def on_error(error: SttError) -> None:
        errors.append(str(error))

    session = LiveTranscription(server.url, "sk", ignore, on_error, model=MODEL)
    try:
        await session.open()
        await session.append(SILENCE)
        await session.append(SILENCE)
        text = await session.finish()
    finally:
        await session.close()
        server.stop()
    assert text == "w1 w2"
    assert errors == []


async def test_a_refused_session_update_fails_the_utterance() -> None:
    server = FakeTranscriptionServer(refuse_update=True)
    server.start()
    errors: list[str] = []

    async def on_error(error: SttError) -> None:
        errors.append(str(error))

    session = LiveTranscription(server.url, "sk", ignore, on_error, model=MODEL)
    try:
        await session.open()
        for _ in range(50):
            if errors:
                break
            await asyncio.sleep(0.02)
        with pytest.raises(SttError, match="integer below minimum value"):
            await session.append(SILENCE)
    finally:
        await session.close()
        server.stop()
    assert errors == [f"speech-to-text backend refused: {RATE_REFUSAL}"]


# ------------------------------------------------------------------- the dialect


def test_the_url_picks_the_dialect() -> None:
    assert isinstance(dialect_for(OPENAI_URL, MODEL), OpenAIDialect)
    assert isinstance(
        dialect_for("wss://ws.example/api-ws/v1/realtime?model=qwen3-asr-flash-realtime", ""),
        AlibabaDialect,
    )
    assert is_transcription_intent("wss://api.openai.com/v1/realtime?foo=1&intent=transcription")
    assert not is_transcription_intent("wss://api.openai.com/v1/realtime?model=gpt-realtime")
    assert not is_transcription_intent("wss://example/realtime?intent=conversation")


def test_deltas_append_and_the_completed_transcript_replaces_them() -> None:
    dialect = OpenAIDialect(MODEL)
    assert dialect.heard({"type": DELTA_EVENT, "item_id": "a", "delta": " Please"})
    assert dialect.heard({"type": DELTA_EVENT, "item_id": "a", "delta": " run"})
    assert dialect.segments == [" Please run"]
    assert dialect.heard({"type": COMPLETED_EVENT, "item_id": "a", "transcript": "Please run."})
    assert dialect.heard({"type": DELTA_EVENT, "item_id": "b", "delta": "然后"})
    assert dialect.segments == ["Please run.", "然后"]
    assert not dialect.heard({"type": "conversation.item.added", "item_id": "b"})


def test_the_utterance_ends_on_the_committed_item_only() -> None:
    dialect = OpenAIDialect(MODEL)
    dialect.audio(pcm(0, 0))
    assert dialect.end() == [{"type": "input_audio_buffer.commit"}]
    # No audio since that commit: nothing more to ask for.
    assert dialect.end() == []
    dialect.heard({"type": COMMITTED_EVENT, "item_id": "b"})
    dialect.heard({"type": COMPLETED_EVENT, "item_id": "a", "transcript": "earlier"})
    assert not dialect.ended
    dialect.heard({"type": COMPLETED_EVENT, "item_id": "b", "transcript": "last"})
    assert dialect.ended


def test_a_transcript_that_lands_before_its_commit_still_ends_the_utterance() -> None:
    dialect = OpenAIDialect(MODEL)
    dialect.heard({"type": COMPLETED_EVENT, "item_id": "a", "transcript": "done"})
    assert not dialect.ended
    dialect.heard({"type": COMMITTED_EVENT, "item_id": "a"})
    assert dialect.ended


def test_16_khz_frames_become_24_khz() -> None:
    assert samples(upsample_to_24k(pcm(0, 300))) == [0, 200, 300]
    assert samples(upsample_to_24k(pcm(0, 300, 600, 900))) == [0, 200, 400, 600, 800, 900]
    assert samples(upsample_to_24k(pcm(-300, 0))) == [-300, -100, 0]
    assert samples(upsample_to_24k(pcm(32767, -32768))) == [32767, -10923, -32768]
    assert samples(upsample_to_24k(pcm(5))) == [5, 5]
    assert upsample_to_24k(b"") == b""
    # A trailing odd byte is not half a sample.
    assert samples(upsample_to_24k(pcm(0, 300) + b"\x01")) == [0, 200, 300]
    assert len(upsample_to_24k(SILENCE)) == len(SILENCE) * 3 // 2


# ---------------------------------------------------------------- through the app


def test_the_live_socket_streams_openai_words_and_ends_on_stop(
    tmp_path: Path, vendor: FakeTranscriptionServer, auth: dict[str, str]
) -> None:
    config = make_config(tmp_path, stt=transcription_config(vendor.url))
    state = build_state(
        config,
        transcriber=RealtimeTranscriber(config.stt),
        polisher=FakePolisher(),
        web_sender=FakeWebPushSender(),
    )
    with (
        TestClient(create_app(state)) as client,
        client.websocket_connect("/ws/stt", headers=auth) as socket,
    ):
        socket.send_bytes(SILENCE)
        first = socket.receive_json()
        socket.send_bytes(SILENCE)
        second = socket.receive_json()
        socket.send_json({"type": "stt.stop"})
        final = drain_until(socket, "stt.final")
    assert first == {"type": "stt.partial", "text": "w1"}
    assert second == {"type": "stt.partial", "text": "w1 w2"}
    assert final == {"type": "stt.final", "text": "w1 w2.", "language": "auto"}


# ------------------------------------------------------------------- the config


def test_an_openai_transcription_url_keeps_the_model_out_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://rc.example.com")
    monkeypatch.setenv("RC_PASSWORD", "hunter2hunter2")
    monkeypatch.delenv("WEB_PUSH_CONTACT", raising=False)
    monkeypatch.setenv("STT_PROVIDER", "realtime")
    monkeypatch.setenv("STT_MODEL", MODEL)
    monkeypatch.setenv("STT_REALTIME_URL", OPENAI_URL)
    config = load_config(load_env_file=False)
    assert config.stt.realtime_url == OPENAI_URL
    assert config.stt.model == MODEL
    assert config.stt.streaming
