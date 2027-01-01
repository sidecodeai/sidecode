"""A held message, or one on its way to its agent, as the record of a stop keeps it (A86).

An item is what `shared.pending_item` and the hub's `_enqueue` make, with what happened to it since.
Most of it is JSON already, the bytes of small files included. A command is its line, the files it
has written stay where they are and are named, and its times are carried over (`carried.Clock`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict
from typing import Any

from ..attachments import Attachment
from .carried import Clock, built
from .command_lines import CommandLine

# How long something has been so, which stands still while no client runs: how long the transcript
# had to show the message, and how long a command has found its terminal in use.
_AGES = ("passed_at", "in_use_since")
# When something happened: the message's arrival, and the prompt box found with words in it.
_MOMENTS = ("arrived", "unsent_at")


def pack(item: dict[str, Any], clock: Clock) -> dict[str, Any]:
    """The item as JSON values."""
    packed = dict(item)
    for key in _AGES:
        if key in packed:
            packed[key] = clock.age(packed[key])
    for key in _MOMENTS:
        if key in packed:
            packed[key] = clock.wall_at(packed[key])
    if "written" in packed:
        packed["written"] = [asdict(file) for file in packed["written"] or []]
    command = packed.get("command")
    if command is not None:
        packed["command"] = asdict(command)
    return packed


def unpack(packed: dict[str, Any], clock: Clock) -> dict[str, Any]:
    """The item again; raises for what is none."""
    item = dict(packed)
    item["id"], item["text"], item["ts"] = str(item["id"]), str(item["text"]), int(item["ts"])
    for key in _AGES:
        if key in item:
            item[key] = clock.aged(float(item[key]))
    for key in _MOMENTS:
        if key in item:
            item[key] = clock.mono_at(float(item[key]))
    if "written" in item:
        item["written"] = [built(Attachment, file) for file in item["written"]]
    command = item.get("command")
    if command is not None:
        aliases = tuple(str(name) for name in command.get("aliases") or ())
        item["command"] = CommandLine(str(command["name"]), command.get("argument"), aliases)
    return item


def pack_all(items: Iterable[dict[str, Any]], clock: Clock) -> list[dict[str, Any]]:
    return [pack(item, clock) for item in items]


def unpack_all(packed: Any, clock: Clock) -> list[dict[str, Any]]:
    return [unpack(item, clock) for item in packed or []]
