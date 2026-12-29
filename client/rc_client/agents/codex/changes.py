"""What a patch does to each file, as the one diff its step and its approval carry.

Codex gives an updated file as a unified diff from the first hunk on, and an added or a deleted one
as its whole content, with no sign on any line. A live item lists the files, a stored one has them
by path.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from io import StringIO
from typing import Any

from ..paths import named, within

_SIGNS = {"add": "+", "delete": "-"}
# The hunk of a file that has none, an empty one or one that only moved. An app knows the names of a
# file by the hunk under them: two changed lines may begin with dashes and pluses of their own.
_NO_LINES = "@@ -0,0 +0,0 @@\n"


@dataclass(frozen=True, slots=True)
class FileChange:
    path: str
    kind: str
    # A unified diff from the first hunk on, with a sign on every line that was changed.
    lines: str


def file_changes(item: dict[str, Any]) -> list[FileChange]:
    """The files a `fileChange` item is about, in the order it has them."""
    return [
        _file_change(str(path or ""), entry)
        for path, entry in _entries(item.get("changes"))
        if isinstance(entry, dict)
    ]


def change_fields(changes: list[FileChange], folder: str | None) -> dict[str, Any]:
    """The `title` and the `diff` of what touches these files, a step or the approval of one."""
    if not changes:
        return {}
    lines = [line for change in changes for line in StringIO(change.lines)]
    # The names of a file say that it is new, or goes. One that stays has its name in the title.
    unnamed = len(changes) == 1 and changes[0].kind not in _SIGNS
    return {
        "title": named([change.path for change in changes]),
        "diff": {
            "path": changes[0].path,
            "additions": sum(line.startswith("+") for line in lines),
            "deletions": sum(line.startswith("-") for line in lines),
            "patch": changes[0].lines
            if unnamed
            else "".join(_under_names(change, folder) for change in changes),
        },
    }


def _entries(changes: Any) -> Iterable[tuple[Any, Any]]:
    if isinstance(changes, dict):
        return changes.items()
    if isinstance(changes, list):
        return ((entry.get("path"), entry) for entry in changes if isinstance(entry, dict))
    return ()


def _file_change(path: str, entry: dict[str, Any]) -> FileChange:
    live = entry.get("kind")
    kind = str((live if isinstance(live, dict) else entry).get("type") or "update")
    keys = ("diff", "unified_diff", "unifiedDiff", "content")
    text = next((str(entry[key]) for key in keys if entry.get(key)), "")
    if entry.get("move_path"):
        # The words a live diff of a moved file ends with. A stored one has the place beside it.
        text += f"\n\nMoved to: {entry['move_path']}"
    return FileChange(path, kind, _whole(text, kind) if kind in _SIGNS else text)


def _whole(content: str, kind: str) -> str:
    """A file that was added or deleted, as one hunk that is all of it."""
    lines = [f"{_SIGNS[kind]}{line}" for line in StringIO(content)]
    if not lines:
        return ""
    span = f"1,{len(lines)}"
    hunk = f"@@ -0,0 +{span} @@\n" if kind == "add" else f"@@ -{span} +0,0 @@\n"
    return hunk + "".join(lines)


def _under_names(change: FileChange, folder: str | None) -> str:
    """The lines of a file, with its two names above them as a patch has them."""
    name = within(change.path, folder)
    before = "/dev/null" if change.kind == "add" else f"a/{name}"
    after = "/dev/null" if change.kind == "delete" else f"b/{name}"
    lines = change.lines if change.lines.startswith("@@") else _NO_LINES + change.lines
    return f"--- {before}\n+++ {after}\n" + lines.removesuffix("\n") + "\n"
