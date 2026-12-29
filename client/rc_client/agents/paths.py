"""File paths the way a step's title has them."""

from __future__ import annotations


def within(path: str, folder: str | None) -> str:
    """`path` without the folder the session is in; one that lies elsewhere stays whole."""
    if folder and path.startswith(folder.rstrip("/") + "/"):
        return path[len(folder.rstrip("/")) + 1 :]
    return path


def named(paths: list[str]) -> str:
    """The first of some files and how many more there are: `a.py`, `a.py +2 more`."""
    first, *more = paths
    return f"{first} +{len(more)} more" if more else first
