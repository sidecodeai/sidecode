"""A message as pi takes it: the person's words, its images, and its other files by path (4.8).

pi's `prompt` and its extension both take an image as base64 content, so an image goes inside, as
it was uploaded and with nothing written. Any other file the device writes under its own state and
names after the words, as it does for every agent that takes a file by reading it (A49); pi opens it
with its own `read`, which asks nobody. An image too large to go inside goes the same way (A78).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...attachments import MAX_ATTACHMENT_BYTES, Attachment, PromptRoom, describe, store
from ...errors import RcError

IMAGE_PREFIX = "image/"


@dataclass(slots=True)
class Prompt:
    """One message, as pi is given it and as its bubble names it."""

    # The words, and after them the files pi opens itself.
    text: str
    # pi's own `ImageContent`: `{type, data, mimeType}`.
    images: list[dict[str, str]] = field(default_factory=list)
    # The `Attachment` metadata of the message's `user_message`, in the order uploaded.
    shown: list[dict[str, Any]] = field(default_factory=list)
    # The files the device wrote for it, which a message pi never took takes back.
    written: list[Attachment] = field(default_factory=list)

    def content(self) -> dict[str, Any]:
        """The `images` field of an RPC `prompt`, when there is anything to send."""
        return {"images": self.images} if self.images else {}

    def bubble(self) -> dict[str, Any]:
        """The `attachments` field of the `user_message`, when there are any."""
        return {"attachments": self.shown} if self.shown else {}


async def build(session_id: str, text: str, uploads: list[dict[str, Any]] | None) -> Prompt:
    """The prompt for `text` and `uploads`; an upload that is not valid refuses the message.

    The image shape is pi's own `{type, data, mimeType}`, verified against a live
    session rather than taken from the documentation, which also shows an
    older nested `source` form that pi no longer accepts.
    """
    items = list(uploads or [])
    carried = {index: _carried(item) for index, item in enumerate(items) if _is_carried(item)}
    files = [item for index, item in enumerate(items) if index not in carried]
    written = await store(session_id, files)
    room = PromptRoom()
    inside = await asyncio.to_thread(lambda: [_inside(file, room) for file in written])
    named = [file for file, image in zip(written, inside, strict=True) if image is None]
    prompt = Prompt(text=describe(text, named), written=written)
    stored = iter(zip(written, inside, strict=True))
    for index in range(len(items)):
        if index in carried:
            image, shown = carried[index]
        else:
            file, image = next(stored)
            shown = {"name": file.name, "mime": file.mime, "size": file.size}
        if image is not None:
            prompt.images.append(image)
        prompt.shown.append(shown)
    return prompt


def _is_carried(item: dict[str, Any]) -> bool:
    """Whether this is an image that came inside the message, whose bytes pi gets as they are."""
    return str(item.get("mime") or "").startswith(IMAGE_PREFIX) and "upload_id" not in item


def _carried(item: dict[str, Any]) -> tuple[dict[str, str] | None, dict[str, Any]]:
    data, mime = item.get("data_base64"), str(item["mime"])
    shown = {"name": str(item.get("name") or "image"), "mime": mime, "size": _decoded_size(data)}
    return _image(str(data), mime), shown


def _inside(file: Attachment, room: PromptRoom) -> dict[str, str] | None:
    """An image that came ahead of the message, when it fits inside the prompt."""
    if not file.mime.startswith(IMAGE_PREFIX) or not room.take(file.size):
        return None
    return _image(base64.b64encode(Path(file.path).read_bytes()).decode("ascii"), file.mime)


def _image(data: str, mime: str) -> dict[str, str]:
    return {"type": "image", "data": data, "mimeType": mime}


def _decoded_size(data: Any) -> int:
    """How many bytes one upload holds, refusing one that is not base64 or too big."""
    if not isinstance(data, str) or not data:
        raise RcError("bad_request", "attachment is missing data_base64")
    try:
        size = len(base64.b64decode(data, validate=True))
    except (binascii.Error, ValueError) as exc:
        raise RcError("bad_request", "attachment is not valid base64") from exc
    if size > MAX_ATTACHMENT_BYTES:
        raise RcError("too_large", "attachment exceeds 6 MiB")
    return size
