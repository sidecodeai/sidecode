"""Commands that do nothing but read files.

Codex has no tool for reading: it runs `cat` or `sed -n`, and its terminal calls that "Read". What
it makes of a command comes with the command, part by part, as `commandActions` on a live item and
`parsedCmd` on a stored one. A command with a part Codex cannot tell is one `unknown` as a whole, so
one that is all `read` does nothing else.
"""

from __future__ import annotations

from typing import Any


def files_read(item: dict[str, Any]) -> list[str]:
    """The files a command reads, each once, or none when that is not all it does."""
    actions = item.get("commandActions") or item.get("parsedCmd")
    if not isinstance(actions, list):
        return []
    paths = [_file_read(action) for action in actions]
    return list(dict.fromkeys(paths)) if all(paths) else []


def _file_read(action: Any) -> str:
    if not isinstance(action, dict) or action.get("type") != "read":
        return ""
    return str(action.get("path") or "")
