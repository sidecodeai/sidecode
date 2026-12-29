"""Which model each of Claude Code's model names runs, as the installed CLI says it.

`opus`, `sonnet` and the others are aliases: the version behind one is the CLI's to choose, by its
own version, the account and the settings, so the device cannot know it from the name. The CLI
lists its models in the answer to an `initialize` request, which costs no model call, writes no
session and, asked as below, runs none of the person's hooks and starts none of their MCP servers.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ...child_env import sanitized_child_env
from ...config import DEFAULT_CLAUDE_SETTING_SOURCES, state_dir
from ...helper_process import run_helper
from ...logging_setup import logger
from ...models import Choice

log = logger("rc_client.claude.models")

ASK_TIMEOUT = 6.0
# What an alias stands for can change without the CLI's version changing.
KEPT_S = 3600.0
# A CLI that did not answer is not asked again with every detection.
FAILED_KEPT_S = 600.0
# Builds remembered at once: one live, one just replaced, and room to spare.
MAX_BUILDS = 4

_ARGS = (
    "--output-format",
    "stream-json",
    "--verbose",
    "--input-format",
    "stream-json",
    # What a session the device starts is given (`adapter.py`), so that both mean the same model.
    "--setting-sources",
    ",".join(DEFAULT_CLAUDE_SETTING_SOURCES),
    "--settings",
    json.dumps({"disableAllHooks": True}),
    "--strict-mcp-config",
    "--no-session-persistence",
)
_ASK = json.dumps(
    {"type": "control_request", "request_id": "models", "request": {"subtype": "initialize"}}
).encode()
# "Opus 5.6" wherever it stands: a row's name, or the head of its description.
_VERSION = r" \d+(?:\.\d+)*\b"


@dataclass(frozen=True, slots=True)
class _Kept:
    until: float
    names: dict[str, str]


_kept: dict[str, _Kept] = {}


async def named(binary: str, models: Sequence[Choice]) -> list[Choice]:
    """`models` under the names that say their version, or as they are where the CLI does not."""
    names = await _names(binary, models)
    return [Choice(model.id, names.get(model.id, model.label)) for model in models]


async def _names(binary: str, models: Sequence[Choice]) -> dict[str, str]:
    # The real path: an update puts the CLI under a path of its own.
    key = os.path.realpath(binary)
    kept = _kept.get(key)
    if kept is not None and time.monotonic() < kept.until:
        return kept.names
    try:
        listed = await _ask(binary)
    except (OSError, TimeoutError, ValueError) as exc:
        log.warning("claude did not list its models", error=type(exc).__name__)
        names, keep = kept.names if kept is not None else {}, FAILED_KEPT_S
    else:
        names, keep = read_names(listed, models), KEPT_S
    _kept.pop(key, None)
    _kept[key] = _Kept(time.monotonic() + keep, names)
    while len(_kept) > MAX_BUILDS:
        del _kept[next(iter(_kept))]
    return names


async def _ask(binary: str) -> list[dict[str, Any]]:
    # In a folder of the device's own: Claude Code reads a project's settings from where it runs.
    folder = state_dir()
    folder.mkdir(parents=True, exist_ok=True)
    done = await run_helper(
        binary,
        *_ARGS,
        timeout=ASK_TIMEOUT,
        env=sanitized_child_env(),
        cwd=str(folder),
        given=_ASK + b"\n",
    )
    for line in done.out.splitlines():
        if b'"control_response"' not in line:
            continue
        frame = json.loads(line)
        if isinstance(frame, dict) and frame.get("type") == "control_response":
            answer = frame.get("response")
            told = answer.get("response") if isinstance(answer, dict) else None
            listed = told.get("models") if isinstance(told, dict) else None
            if isinstance(listed, list):
                return [row for row in listed if isinstance(row, dict)]
    raise ValueError("no list of models")


def read_names(listed: Sequence[dict[str, Any]], models: Sequence[Choice]) -> dict[str, str]:
    """The name of each model of ours that the CLI's list says the version of, by its id.

    A row says it in its name ("Opus 5.6") or in front of its description ("Opus 5.6 · For complex
    work"), which is also where the default model's row names the one it stands for.
    """
    rows = {row.get("value"): row for row in listed}
    families = [model.label for model in models if model.id != "default"]
    names: dict[str, str] = {}
    for model in models:
        row = rows.get(model.id)
        if row is None:
            continue
        is_default = model.id == "default"
        family = "|".join(map(re.escape, families)) if is_default else re.escape(model.label)
        told = f"{row.get('displayName') or ''}\n{row.get('description') or ''}"
        found = re.search(rf"\b(?:{family}){_VERSION}", told)
        if found is not None:
            names[model.id] = f"{model.label} ({found[0]})" if is_default else found[0]
    return names
