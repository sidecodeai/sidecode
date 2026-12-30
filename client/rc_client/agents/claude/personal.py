"""The person's own skills and commands, for the Claude Code sessions the device runs (A80).

Such a session starts without the person's settings, which can approve a tool before they see the
card (`adapter.py`), and Claude Code then leaves out `~/.claude/skills` and `~/.claude/commands`
too. So the device hands it those two as a plugin: a folder of its own with a manifest and a link to
each. Nothing else of `~/.claude` is reached through it, and nothing in there is ever written.

A plugin folder is named after what it links to and is not changed once it stands. When one of the
two comes or goes the next session gets another folder, and one that runs keeps its own. Claude Code
would load hooks and servers from there as well, so a folder that is not exactly as the device made
it is made anew before it is used.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path

from ...config import state_dir
from ...logging_setup import logger
from .home import config_dir

log = logger("rc_client.claude.personal")

# Claude Code puts it in front of each name: `/user:release-notes`.
NAME = "user"
PREFIX = f"{NAME}:"
FOLDERS = ("skills", "commands")
_MANIFEST_DIR = ".claude-plugin"
_MANIFEST_FILE = "plugin.json"
_MANIFEST = json.dumps(
    {"name": NAME, "version": "1.0.0", "description": "The person's own skills and commands"}
)
# What a folder is called while it is being made, or taken away.
_UNFINISHED = ".unfinished-"

_making = threading.Lock()


async def plugin_for(sources: Sequence[str]) -> str | None:
    """The plugin folder for a session with these settings; None when it needs or gets none.

    One that is given the person's settings has their skills and commands with them.
    """
    return None if "user" in sources else await asyncio.to_thread(plugin)


def plugin() -> str | None:
    """The plugin folder; None when the person has neither folder, or it cannot be made."""
    links = {name: os.path.abspath(config_dir() / name) for name in FOLDERS}
    links = {name: target for name, target in links.items() if os.path.isdir(target)}
    if not links:
        return None
    try:
        with _making:
            return str(_stands(links))
    except OSError as exc:
        log.warning("the person's skills are left out of a session", error=type(exc).__name__)
        return None


def _stands(links: dict[str, str]) -> Path:
    """The folder with these links, made when it is not there or not as it was made."""
    # Resolved once, as the attachments' folder is: the state folder may be reached through a link.
    root = Path(os.path.realpath(state_dir())) / "claude-personal"
    if root.is_symlink():
        raise NotADirectoryError(str(root))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    told = json.dumps([_MANIFEST, sorted(links.items())]).encode("utf-8")
    folder = root / hashlib.sha256(told).hexdigest()[:12]
    if not _is_whole(folder, links):
        _make(root, folder, links)
    return folder


def _is_whole(folder: Path, links: dict[str, str]) -> bool:
    manifest = folder / _MANIFEST_DIR / _MANIFEST_FILE
    try:
        return (
            not any(path.is_symlink() for path in (folder, manifest.parent, manifest))
            and set(os.listdir(folder)) == {_MANIFEST_DIR, *links}
            and os.listdir(manifest.parent) == [_MANIFEST_FILE]
            and manifest.read_text(encoding="utf-8") == _MANIFEST
            and all(os.readlink(folder / name) == target for name, target in links.items())
        )
    except (OSError, ValueError):
        return False


def _make(root: Path, folder: Path, links: dict[str, str]) -> None:
    """Put a new folder in place whole, so that no session ever starts with half of one."""
    for left in root.glob(f"{_UNFINISHED}*"):
        _remove(left)
    made = Path(tempfile.mkdtemp(prefix=_UNFINISHED, dir=root))
    (made / _MANIFEST_DIR).mkdir()
    (made / _MANIFEST_DIR / _MANIFEST_FILE).write_text(_MANIFEST, encoding="utf-8")
    for name, target in links.items():
        (made / name).symlink_to(target, target_is_directory=True)
    if os.path.lexists(folder):
        aside = root / f"{_UNFINISHED}{folder.name}"
        os.rename(folder, aside)
        os.rename(made, folder)
        _remove(aside)
    else:
        os.rename(made, folder)


def _remove(path: Path) -> None:
    """Take a folder of the device's away. A link in it goes, never what it points to."""
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    else:
        shutil.rmtree(path, ignore_errors=True)
