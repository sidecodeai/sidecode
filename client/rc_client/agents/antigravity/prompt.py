"""A message as the content of an ACP prompt: the person's words, then their files (4.8, A64).

`agy` takes an image as image content, so one that came inside the message goes as it was uploaded
and nothing is written. Every other file the device writes under its own state, as for every agent
(A49): a text file then goes with its text embedded in the prompt, so `agy` needs no tool to read
it, an image that came ahead of the message (A78) as image content, and any other file, or one too
large to go inside, as a link to the file written (`resource_link`), whose read the device allows
itself. The words are the person's own, unchanged: nothing is added to them.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...attachments import MAX_ATTACHMENT_BYTES, Attachment, PromptRoom, store
from ...errors import RcError

# The images `agy`'s models read; any other picture goes as a file.
IMAGE_TYPES = frozenset(
    {"image/png", "image/jpeg", "image/webp", "image/gif", "image/heic", "image/heif"}
)
# Text files that are not `text/*`, read as text when they are UTF-8.
TEXT_TYPES = frozenset(
    {
        "application/json",
        "application/xml",
        "application/x-yaml",
        "application/yaml",
        "application/toml",
        "application/javascript",
        "application/x-sh",
        "application/sql",
    }
)


@dataclass(slots=True)
class Prompt:
    """One message, as `agy` is given it and as its bubble names it."""

    blocks: list[dict[str, Any]] = field(default_factory=list)
    # The `Attachment` metadata of the message's `user_message`, in the order uploaded.
    shown: list[dict[str, Any]] = field(default_factory=list)
    # The files the device wrote for it, which a message `agy` never took takes back.
    written: list[Attachment] = field(default_factory=list)


async def build(session_id: str, text: str, uploads: list[dict[str, Any]] | None) -> Prompt:
    """The prompt for `text` and `uploads`; an upload that is not valid refuses the message."""
    items = list(uploads or [])
    images = {index: _carried(item) for index, item in enumerate(items) if _is_carried(item)}
    files = [item for index, item in enumerate(items) if index not in images]
    written = await store(session_id, files)
    room = PromptRoom()
    linked = iter(await asyncio.to_thread(lambda: [_file(file, room) for file in written]))
    stored = iter(written)
    prompt = Prompt(written=written)
    if text:
        prompt.blocks.append({"type": "text", "text": text})
    for index in range(len(items)):
        image = images.get(index)
        if image is not None:
            block, shown = image
        else:
            file = next(stored)
            block, shown = next(linked), {"name": file.name, "mime": file.mime, "size": file.size}
        prompt.blocks.append(block)
        prompt.shown.append(shown)
    return prompt


def _is_carried(item: dict[str, Any]) -> bool:
    """Whether this is an image that came inside the message, whose bytes `agy` gets as they are."""
    return str(item.get("mime") or "").lower() in IMAGE_TYPES and "upload_id" not in item


def _carried(item: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    mime = str(item.get("mime") or "").lower()
    data = item.get("data_base64")
    if not isinstance(data, str) or not data:
        raise RcError("bad_request", "attachment is missing data_base64")
    try:
        size = len(base64.b64decode(data, validate=True))
    except (binascii.Error, ValueError) as exc:
        raise RcError("bad_request", "attachment is not valid base64") from exc
    if size > MAX_ATTACHMENT_BYTES:
        raise RcError("too_large", "attachment exceeds 6 MiB")
    name = str(item.get("name") or "image")
    return _image(mime, data), {"name": name, "mime": mime, "size": size}


def _image(mime: str, data: str) -> dict[str, Any]:
    return {"type": "image", "mimeType": mime, "data": data}


def _file(file: Attachment, room: PromptRoom) -> dict[str, Any]:
    uri = Path(file.path).as_uri()
    mime = file.mime.lower()
    if mime in IMAGE_TYPES and room.take(file.size):
        return _image(mime, base64.b64encode(Path(file.path).read_bytes()).decode("ascii"))
    text = _text(file, room)
    if text is not None:
        return {"type": "resource", "resource": {"uri": uri, "mimeType": file.mime, "text": text}}
    return {
        "type": "resource_link",
        "uri": uri,
        "name": file.name,
        "mimeType": file.mime,
        "size": file.size,
    }


def _text(file: Attachment, room: PromptRoom) -> str | None:
    """The file's text when it is a text file in UTF-8 that fits; None for anything else."""
    mime = file.mime.lower().split(";", 1)[0].strip()
    if not mime.startswith("text/") and mime not in TEXT_TYPES:
        return None
    if not room.take(file.size):
        return None
    try:
        return Path(file.path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
