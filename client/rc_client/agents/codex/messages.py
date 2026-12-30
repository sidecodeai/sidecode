"""A person's message as Codex's own records keep it."""

from __future__ import annotations

from ...attachments import split_prompt
from ..base import Emit


def plain_message(emit: Emit) -> Emit:
    """A message without the paths of the files a device wrote for it (A49); others unchanged."""
    if emit.kind != "user_message":
        return emit
    said, files = split_prompt(str(emit.fields.get("text") or ""))
    fields = {**emit.fields, "text": said}
    if files:
        fields["attachments"] = files
    return Emit(emit.kind, fields)
