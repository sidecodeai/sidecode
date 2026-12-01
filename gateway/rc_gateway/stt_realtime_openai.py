"""OpenAI's own Realtime transcription session: the second dialect of the ``realtime`` backend.

An ``STT_REALTIME_URL`` whose query says ``intent=transcription``
(``wss://api.openai.com/v1/realtime?intent=transcription``) opens a GA transcription session. The
model goes in ``session.update``, never in the URL, and the beta header must not be sent: the GA
endpoint answers it with ``beta_api_shape_disabled`` and closes the socket. How
``gpt-live-transcribe`` and ``gpt-realtime-whisper`` answer settles the rest:

- the input rate must be at least 24 kHz, so the apps' 16 kHz frames are resampled here;
- neither model takes server or semantic VAD, so ``turn_detection`` is null and the one commit is
  sent on Done; a 25 s dictation needed no other, and its transcript followed in under a second;
- ``….delta`` events arrive while the audio still flows, append only, under the item id the commit
  later names, and ``….completed`` carries that item's whole transcript;
- no event names a language, so the utterance's is ``auto``.
"""

from __future__ import annotations

import sys
from array import array
from typing import Any

#: The lowest input rate OpenAI's transcription session accepts; the apps send 16 kHz.
INPUT_RATE = 24000

DELTA_EVENT = "conversation.item.input_audio_transcription.delta"
COMPLETED_EVENT = "conversation.item.input_audio_transcription.completed"
FAILED_EVENT = "conversation.item.input_audio_transcription.failed"
COMMITTED_EVENT = "input_audio_buffer.committed"


class OpenAIDialect:
    """One utterance of OpenAI's transcription session: the frames it takes, the words it heard."""

    #: The events that refuse the utterance: a request error, or an item it could not transcribe.
    refusals = ("error", FAILED_EVENT)

    def __init__(self, model: str) -> None:
        self.model = model
        self.headers: dict[str, str] = {}
        self.ended = False
        # Each audio item's words, in the order the vendor first spoke of it.
        self._items: dict[str, str] = {}
        self._completed: set[str] = set()
        # Audio sent since the last commit: what a commit on Done is for.
        self._fresh_audio = False
        # The item the commit on Done made, whose transcript ends the utterance.
        self._awaited: str | None = None

    @property
    def segments(self) -> list[str]:
        return list(self._items.values())

    @property
    def language(self) -> str:
        return "auto"

    def session_update(self) -> dict[str, Any]:
        audio_input = {
            "format": {"type": "audio/pcm", "rate": INPUT_RATE},
            "transcription": {"model": self.model},
            "turn_detection": None,
        }
        return {
            "type": "session.update",
            "session": {"type": "transcription", "audio": {"input": audio_input}},
        }

    def audio(self, pcm: bytes) -> bytes:
        self._fresh_audio = True
        return upsample_to_24k(pcm)

    def end(self) -> list[dict[str, Any]]:
        """The commit that closes the audio, when any was sent since the last one."""
        if not self._fresh_audio:
            return []
        self._fresh_audio = False
        return [{"type": "input_audio_buffer.commit"}]

    def heard(self, event: dict[str, Any]) -> bool:
        """Take one event from the vendor; whether the words heard so far changed."""
        kind = event.get("type")
        item = str(event.get("item_id") or "")
        if kind == DELTA_EVENT:
            self._items[item] = self._items.get(item, "") + str(event.get("delta") or "")
            return True
        if kind == COMPLETED_EVENT:
            self._items[item] = str(event.get("transcript") or "")
            self._completed.add(item)
            self.ended = self.ended or item == self._awaited
            return True
        if kind == COMMITTED_EVENT:
            self._awaited = item
            self.ended = item in self._completed
        return False


def upsample_to_24k(pcm: bytes) -> bytes:
    """16 kHz mono PCM16 as 24 kHz: three samples for every two, linearly interpolated.

    Each frame is resampled on its own, so the one point a frame's last sample shares with the
    next frame's first holds the last sample instead: a third of a sample step, once per frame.
    """
    samples = array("h", pcm[: len(pcm) - len(pcm) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    resampled = array("h")
    last = len(samples) - 1
    for index in range((3 * len(samples) + 1) // 2):
        position, thirds = divmod(2 * index, 3)
        here = samples[position]
        there = samples[min(position + 1, last)]
        resampled.append(here + round((there - here) * thirds / 3))
    if sys.byteorder == "big":
        resampled.byteswap()
    return resampled.tobytes()
