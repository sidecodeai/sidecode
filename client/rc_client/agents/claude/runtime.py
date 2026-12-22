"""Locate the `claude` executable this device should drive and read its version."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from ...channel.paths import path_candidates
from ...helper_process import run_helper

VERSION_TIMEOUT = 3.0
_VERSION_RE = re.compile(r"(?<!\d)(\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?)")

CLAUDE_HOME = Path.home() / ".claude"
PROJECTS_DIR = CLAUDE_HOME / "projects"


def candidate_paths() -> list[str]:
    """Resolution order: explicit override, PATH, then the standard install spots."""
    explicit = os.environ.get("RC_CLAUDE_BIN", "").strip()
    candidates: list[str] = []
    if explicit:
        candidates.append(os.path.expanduser(explicit))
    candidates.extend(path_candidates("claude"))
    home = Path.home()
    candidates.extend(
        str(path)
        for path in (
            home / ".local/bin/claude",
            home / ".claude/local/claude",
            home / ".npm-global/bin/claude",
            Path("/usr/local/bin/claude"),
            Path("/opt/homebrew/bin/claude"),
            home / "node_modules/.bin/claude",
            home / ".yarn/bin/claude",
        )
    )
    return candidates


def resolve_binary() -> str | None:
    """The real executable, never the device's own shim.

    The shim only appends channel flags for a person at a terminal, but the
    daemon drives Claude over pipes, so pointing the SDK at the wrapper would
    only add a process to every session.
    """
    from ...channel.shim import is_shim

    seen: set[str] = set()
    for candidate in candidate_paths():
        path = os.path.abspath(os.path.expanduser(candidate))
        real = os.path.realpath(path)
        if real in seen:
            continue
        seen.add(real)
        if os.path.isfile(path) and os.access(path, os.X_OK) and not is_shim(path):
            return path
    return None


async def probe_version(path: str) -> str | None:
    try:
        done = await run_helper(path, "--version", timeout=VERSION_TIMEOUT, stderr=subprocess.PIPE)
    except (OSError, TimeoutError):
        return None
    match = _VERSION_RE.search(
        done.out.decode("utf-8", "replace") + done.err.decode("utf-8", "replace")
    )
    return match.group(1) if match else None
