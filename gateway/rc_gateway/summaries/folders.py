"""What a project is: a folder, and one account's sessions that work in it or below it (A74).

Paths are compared part by part, so ``/a/b`` holds ``/a/b/c`` and not ``/a/bc``, and a trailing
separator changes nothing. A Windows path, which starts with a drive letter or ``\\\\``, is split on
both separators and compared without regard to case. The paths are what the computers reported;
nothing here looks at a disk.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_WINDOWS = re.compile(r"[A-Za-z]:|\\\\")
_WINDOWS_SEPARATORS = re.compile(r"[\\/]+")


@dataclass(frozen=True)
class Folder:
    #: What the path starts from: ``\`` on Windows, ``/``, or nothing when it is not absolute.
    root: str
    parts: tuple[str, ...]

    def holds(self, other: Folder) -> bool:
        """Whether ``other`` is this folder or lies below it."""
        return self.root == other.root and other.parts[: len(self.parts)] == self.parts


def folder_of(path: str) -> Folder:
    if _WINDOWS.match(path):
        parts = _WINDOWS_SEPARATORS.split(path.casefold())
        return Folder("\\", tuple(part for part in parts if part))
    root = "/" if path.startswith("/") else ""
    return Folder(root, tuple(part for part in path.split("/") if part))


@dataclass(frozen=True)
class Project:
    """A folder of one account, on one computer or, with ``computer_id`` None, on all of them."""

    username: str
    computer_id: str | None
    folder: Folder
